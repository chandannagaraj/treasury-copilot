import os
import sys

from dotenv import load_dotenv
from pydantic import BaseModel, Field
from langchain.chat_models import init_chat_model
from langchain_core.prompts import ChatPromptTemplate
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_chroma import Chroma

load_dotenv()

# The vector database we filled with ingest.py
embeddings = GoogleGenerativeAIEmbeddings(model=os.environ["EMBEDDING_MODEL"])
store = Chroma(
    collection_name="policies",
    embedding_function=embeddings,
    persist_directory=os.environ.get("CHROMA_DIR", "chroma_db"),
)


# The "form" the AI must fill in
class Answer(BaseModel):
    found: bool = Field(
        description="True only if the policy excerpts clearly answer the question"
    )
    answer: str = Field(
        description="Short answer using only the excerpts, or a note that the policy does not cover it"
    )
    sources: list[str] = Field(
        description="File names of the excerpts actually used for the answer"
    )


model = init_chat_model(os.environ["MODEL_NAME"], model_provider="google_genai")

chain = ChatPromptTemplate.from_messages([
    ("system",
     "You are a treasury policy assistant. Answer ONLY from the policy excerpts below. "
     "If the excerpts do not clearly answer the question, set found to false and say "
     "that the policy does not cover it. Never guess numbers. "
     "List the file names of the excerpts you used.\n\nEXCERPTS:\n{context}"),
    ("human", "{question}"),
]) | model.with_structured_output(Answer)

question = " ".join(sys.argv[1:]) or (
    "What share of confirmed receivables due within 90 days must be hedged?"
)

# RETRIEVE: find the 4 chunks whose meaning is closest to the question
hits = store.similarity_search(question, k=4)

print("QUESTION:", question)
print("\n--- Excerpts found in the vector database ---")
for h in hits:
    preview = h.page_content.replace("\n", " ")[:90]
    print(f"[{h.metadata['source']}] {preview}...")

# GENERATE: let the AI answer using only those excerpts
context = "\n\n".join(f"[{h.metadata['source']}]\n{h.page_content}" for h in hits)
result = chain.invoke({"context": context, "question": question})

print("\n--- Answer ---")
print("Found in policy:", result.found)
print(result.answer)
print("Sources:", ", ".join(result.sources) if result.sources else "none")
