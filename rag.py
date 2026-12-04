"""Policy Q&A (RAG) as a reusable function. Same logic as ask.py."""
import os
from functools import lru_cache

from dotenv import load_dotenv
from pydantic import BaseModel, Field
from langchain.chat_models import init_chat_model
from langchain_core.prompts import ChatPromptTemplate
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_chroma import Chroma

load_dotenv()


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


@lru_cache(maxsize=1)
def _components():
    """Build the slow parts once and reuse them."""
    embeddings = GoogleGenerativeAIEmbeddings(model=os.environ["EMBEDDING_MODEL"])
    store = Chroma(
        collection_name="policies",
        embedding_function=embeddings,
        persist_directory=os.environ.get("CHROMA_DIR", "chroma_db"),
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
    return store, chain


def answer_policy_question(question: str, k: int = 4) -> dict:
    store, chain = _components()
    hits = store.similarity_search(question, k=k)
    context = "\n\n".join(f"[{h.metadata['source']}]\n{h.page_content}" for h in hits)
    result = chain.invoke({"context": context, "question": question})
    return {
        "found": result.found,
        "answer": result.answer,
        # only show sources when something was actually found
        "sources": result.sources if result.found else [],
        "excerpts": [
            {"source": h.metadata["source"], "text": h.page_content} for h in hits
        ],
    }
