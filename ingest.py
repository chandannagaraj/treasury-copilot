import os
import shutil
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_chroma import Chroma

load_dotenv()

POLICY_DIR = Path("policies")
DB_DIR = os.environ.get("CHROMA_DIR", "chroma_db")

# 1. LOAD: read every policy file and remember which file it came from
docs = []
for path in sorted(POLICY_DIR.glob("*.md")):
    docs.append(
        Document(
            page_content=path.read_text(encoding="utf-8"),
            metadata={"source": path.name},
        )
    )
print(f"Loaded {len(docs)} policy files")

# 2. SPLIT: cut each file into small overlapping pieces ("chunks")
splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=60)
chunks = splitter.split_documents(docs)
print(f"Split into {len(chunks)} chunks")

# 3. EMBED + STORE: turn each chunk into numbers and save them in the vector database
shutil.rmtree(DB_DIR, ignore_errors=True)  # start fresh so re-running never duplicates
embeddings = GoogleGenerativeAIEmbeddings(model=os.environ["EMBEDDING_MODEL"])
Chroma.from_documents(
    documents=chunks,
    embedding=embeddings,
    collection_name="policies",
    persist_directory=DB_DIR,
)
print(f"Saved to vector database in the '{DB_DIR}' folder")
