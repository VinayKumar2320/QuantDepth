# Deployment Guide

## Free Primary Hosting: Streamlit Community Cloud

CryptoQuant runs natively on **Streamlit Community Cloud** (free tier) with zero external databases, zero Redis requirement, and zero API keys.

### Configuration
- **Repository:** `https://github.com/VinayKumar2320/CryptoQuant`
- **Branch:** `main`
- **Main file path:** `app.py`
- **Python version:** `3.12` (selected in **Advanced Settings** — Streamlit Community Cloud ignores `runtime.txt`)
- **Dependencies:** `requirements.txt` (lean production dependencies only; dev tools & FastAPI live in `requirements-dev.txt`)
- **Default mode:** `Offline Demonstration` (synthetic deterministic datasets; zero network required)

### Cloud Runtime & Isolation Guarantees
- Each visitor session receives an isolated `st.session_state["portfolio_ledger"]`, isolated temporary SQLite DB (`tempfile.gettempdir()/cryptoquant_sessions/<session_id>/cryptoquant.db`), and isolated export directory.
- Uploaded TCA CSV files are processed strictly in memory with a 10 MB upload cap (`server.maxUploadSize = 10` in `.streamlit/config.toml`).
- `MarketDataService` enforces a bounded TTL cache (`max_cache_entries = 128`) so memory stays flat on free hosting.
- Cloud-local SQLite files are ephemeral and reset when a session restarts or the container cycles.

## Local Startup (macOS / Linux / Windows)

```bash
git clone https://github.com/VinayKumar2320/CryptoQuant.git
cd CryptoQuant
python3.12 -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
streamlit run app.py --server.port=8501
```

Optional FastAPI service:
```bash
uvicorn src.api.main:app --host 127.0.0.1 --port 8000 --reload
```

## Docker Compose (Optional Local Container Stack)

```bash
docker compose up --build -d
docker compose down
```
