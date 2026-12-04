"""Start-up script used inside Docker.

First start: build the policy search index (needs the Gemini key).
Every start: launch the dashboard.
"""
import os
import subprocess
import sys
from pathlib import Path

chroma_dir = Path(os.environ.get("CHROMA_DIR", "chroma_db"))
marker = chroma_dir / ".ingested"

if not marker.exists():
    print("First start: building the policy index (this calls the Gemini API)...")
    result = subprocess.run([sys.executable, "ingest.py"])
    if result.returncode == 0:
        chroma_dir.mkdir(parents=True, exist_ok=True)
        marker.touch()
    else:
        print(
            "WARNING: could not build the policy index. Check GOOGLE_API_KEY and "
            "EMBEDDING_MODEL in your .env file. The Policy Q&A page will not work "
            "until this succeeds; it will be retried on the next start."
        )

# Replace this process with Streamlit so Docker's stop signal reaches it.
os.execvp(
    "streamlit",
    [
        "streamlit", "run", "dashboard.py",
        "--server.address=0.0.0.0",
        "--server.port=8501",
        "--server.headless=true",
    ],
)
