# Recipe for building the Treasury Copilot image.
# Read it top to bottom: each line is one step.

# 1. Start from a ready-made small Linux with Python 3.13 installed.
FROM python:3.13-slim

# 2. Python settings: no .pyc clutter, and print logs immediately.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# 3. Work inside the /app folder (created if missing).
WORKDIR /app

# 4. Install the packages FIRST. Docker remembers each step (a "layer"), so as
#    long as requirements.txt is unchanged, rebuilds skip this slow step.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 5. Now copy the project code in. (.dockerignore keeps secrets out.)
COPY . .

# 6. Do not run as the all-powerful root user. Make a normal user, and a
#    "state" folder for data that must survive restarts.
RUN useradd --create-home appuser \
    && mkdir -p /app/state \
    && chown -R appuser:appuser /app
USER appuser

# 7. Tell the app where to keep its data: the audit database, the signing
#    keys and the vector database all live in /app/state.
ENV AUDIT_DB=/app/state/audit.db \
    KEY_DIR=/app/state/keys \
    CHROMA_DIR=/app/state/chroma_db

# 8. Streamlit listens on port 8501.
EXPOSE 8501

# 9. Docker asks the app "are you alive?" every 30 seconds.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"

# 10. What runs when the container starts.
CMD ["python", "start.py"]
