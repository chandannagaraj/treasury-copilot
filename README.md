# Treasury Copilot

![CI](https://github.com/chandannagaraj/treasury-copilot/actions/workflows/ci.yml/badge.svg)

An AI-assisted treasury workbench: it finds foreign-exchange (FX) hedging gaps, explains them in plain English, routes approvals under a company policy, and keeps a **tamper-evident audit trail signed with post-quantum cryptography**.

> **Demo project. All data, policies, names and FX rates are made up.** This is not financial advice and not a production system. See [Limitations](#limitations).

**FX exposure and approvals**

![FX exposure, top of page](screenshots/fx-exposure.png)
![FX exposure, items outside policy](screenshots/fx-exposure1.png)

| Audit trail | Security demo |
|---|---|
| ![Audit trail](screenshots/audit-trail.png) | ![Security demo](screenshots/security-demo.png) |

**Crypto inventory (CBOM)**

![Crypto inventory](screenshots/crypto-inventory.png)

## What it does

- **FX exposure check.** Reads sample invoices and existing hedges, groups them by currency and maturity bucket, and compares the hedge ratio with the hedging policy (for example, 80–100% for exposures due in 0–90 days). Items outside policy become approval cards.
- **Approval workflow.** Who may approve what comes from the approval matrix: Treasury Manager up to INR 2 crore, Head of Treasury up to 10 crore, CFO above that. Anything over INR 5 crore needs two different approvers. The initiator can never approve.
- **Policy Q&A.** Ask questions about the policy documents. Answers come only from the documents, show their sources, and say "not found" instead of guessing.
- **Audit trail.** Every decision is stored in a hash chain and signed with ML-DSA-65 (post-quantum) and Ed25519 (classical).
- **Security demo.** Play an attacker who edits the database file directly, then watch the integrity check catch it, even when the attacker recalculates the hash.
- **Crypto inventory (CBOM).** A list of the cryptography the app uses and whether each piece is quantum-safe.

## Design principles

1. **Code calculates, AI only explains.** Exposures, hedge ratios, approval limits and signatures are plain, tested Python. The language model never produces a number. It receives the results and writes a briefing, and its prompt forbids calculating or inventing figures.
2. **Rules are code, not prompts.** Approval limits and segregation of duties live in `approval_rules.py` and have unit tests.
3. **A human decides.** The AI proposes. A person with the right role approves or rejects, with a written reason.
4. **Say "I don't know".** The policy assistant returns a `found` flag. When the documents do not cover a question, it says so and shows no sources.

## How it fits together

```mermaid
flowchart LR
    CSV[("Invoices and hedges (CSV)")] --> E["exposure.py: Python calculates"]
    E --> G{"LangGraph workflow: fx_graph.py"}
    G -->|"out of policy"| X["Gemini explains in plain English"]
    G -->|"all within policy"| N["No action needed"]
    X --> A["Approval cards: approval_rules.py"]
    A --> L[("Signed audit trail: hash chain + ML-DSA-65 + Ed25519")]
    P["Policy documents"] --> R["RAG: ChromaDB + Gemini"] --> Q["Policy Q&A page"]
```

The workflow in `fx_graph.py` is a LangGraph `StateGraph`: an `analyze` node (code), a conditional route, an `explain` node (AI), and then either `pending_approval` or `no_action`.

## Post-quantum security

Treasury records must stay trustworthy for years. A future quantum computer could break today's public-key signatures (RSA, elliptic curves such as Ed25519), and attackers may already be collecting data to attack later ("harvest now, decrypt later"). So this project signs its audit records in a way that is designed to resist that:

- **ML-DSA-65** (NIST FIPS 204), a post-quantum digital signature, using the Python `cryptography` library (version 48 or later).
- **Hybrid signing.** Every record also carries an **Ed25519** signature. If either algorithm is ever broken, the other still protects the record.
- **Hash chain.** Each record includes the SHA-256 hash of the one before it, so deleting or reordering records is detectable.
- **Crypto agility.** All signing code is in `crypto_service.py`, and the algorithms in use are listed in one place (`ACTIVE_SUITE`), so switching is a small change.
- **CBOM.** `crypto-bom.json` is a simple cryptography bill of materials, shown in the app.
- **The cost:** an ML-DSA-65 public key is 1,952 bytes and a signature is 3,309 bytes, against 32 and 64 bytes for Ed25519. The Crypto inventory page shows this.

NIST also standardised ML-KEM (FIPS 203) for key exchange and SLH-DSA (FIPS 205) for hash-based signatures. This project does not use them yet.

## Tech stack

Python 3.13 · LangChain · LangGraph · Google Gemini (chat and embeddings) · ChromaDB · Streamlit · SQLite · `cryptography` · pytest · Docker · GitHub Actions

## Run it on your computer (Windows PowerShell)

You need Python 3.13 and a free Google Gemini API key.

```powershell
git clone https://github.com/chandannagaraj/treasury-copilot.git
cd treasury-copilot
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

copy .env.example .env          # then open .env and fill in your values
python ingest.py                # builds the policy search index (calls the Gemini API)
streamlit run dashboard.py
```

Smaller demos you can run from the command line:

```powershell
python exposure.py      # the exposure engine, no AI
python fx_graph.py      # the LangGraph workflow with the AI briefing
python audit_demo.py    # sign records, then tamper and detect it
python ask.py           # ask a policy question in the terminal
```

## Run it with Docker

```powershell
copy .env.example .env          # fill in your values
docker compose up --build
```

Then open http://localhost:8501. The first start builds the policy index. The audit trail, keys and index are kept in a Docker volume, so they survive restarts. `docker compose down -v` wipes them.

## Tests and automated checks

```powershell
pip install pytest
pytest
```

The tests cover the exposure engine, the approval limits (including the boundary values), segregation of duties, signature verification, key sizes, and the audit trail catching both a basic and a skilled tamper. They need no API key and no internet. On every push, GitHub Actions runs the tests and builds the Docker image (see `.github/workflows/ci.yml`).

## Project layout

```
dashboard.py        Streamlit app (5 pages)
exposure.py         FX exposure engine (plain Python)
fx_graph.py         LangGraph workflow (code -> AI explanation -> approvals)
approval_rules.py   Who may approve what, segregation of duties
rag.py, ingest.py   Policy search: load, chunk, embed, answer with sources
ask.py              Terminal version of the policy Q&A
crypto_service.py   ML-DSA-65 + Ed25519 signing, crypto agility
audit.py            Hash-chained, signed audit trail (SQLite)
audit_demo.py       Command-line tamper demo
crypto-bom.json     Cryptography bill of materials
policies/           Made-up policy documents
data/               Made-up invoices and hedges
tests/              pytest tests
Dockerfile, docker-compose.yml, start.py    Container setup
```

## Limitations

- **Made-up data.** FX rates are fixed sample values and the policies are invented. Nothing here reflects any real company.
- **No real login.** The role dropdown is self-declared in this demo. A real system needs authentication so a role cannot simply be claimed.
- **Keys are stored in a local folder** for the demo. A real system would use a managed key vault or an HSM, and would add key rotation and revocation, which are not implemented.
- **No encryption of stored data.** Only integrity (signatures) is covered, not confidentiality.
- **TLS and the cloud provider's post-quantum support** are outside this application and are marked "unknown" in the CBOM.
- **AI answers can be wrong.** The policy assistant is limited to 4 short documents and always shows its sources. Check them.
- **No REST API yet.** The app is a Streamlit front end calling Python modules directly.

## How it was built

I built this as a learning project while picking up Python, LangChain and LangGraph, using Claude (an AI assistant) to write and explain code step by step. I ran and tested every part myself, and I can explain how each file works. I mention it so the repository is honest about how it was made.

## Roadmap

REST API with FastAPI · real authentication and roles · key vault for the signing keys · cloud deployment · live FX rates.
