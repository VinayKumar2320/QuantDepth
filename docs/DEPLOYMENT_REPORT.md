# QuantDepth — Deployment Report

## Summary

| Field | Value |
|---|---|
| **Final Project Name** | **QuantDepth** — Crypto Market Liquidity & Trade Execution Intelligence Platform |
| **GitHub Repository** | https://github.com/VinayKumar2320/QuantDepth (renamed from `CryptoQuant`, full history preserved) |
| **Live Application URL** | https://quantdepth.streamlit.app |
| **Hosting Provider** | Streamlit Community Cloud (Free Tier) |
| **Hosting Cost** | **$0 / month** |
| **Branch / Entry Point** | `main` / `app.py` |
| **Production Python Runtime** | **Python 3.12** (explicitly selected in Streamlit Advanced Settings; prevents PyArrow source build failures seen on Python 3.14) |
| **Dependencies** | `requirements.txt` (lean production deps only; dev tools & optional FastAPI in `requirements-dev.txt`) |
| **CI Workflow Status** | **PASSING** — [`QuantDepth CI #51134451662`](https://github.com/VinayKumar2320/QuantDepth/actions/runs/51134451662) (`success` in `45s`) |
| **Rebrand Commit Hash** | `28191f4` (`feat: rebrand CryptoQuant as QuantDepth and finalize public deployment`) |

## Regression Test & Coverage Results

Measured on `Darwin 25.6.0 (arm64)` with Python `3.12.16` after complete rebranding:
- **Pytest:** `55 passed, 0 failed` in `14.93s`
- **Source Coverage (`src/`, excl. `src/api/*` per `pyproject.toml`):** **90%** (`2,684` statements, `255` missed)
- **Ruff Lint:** `All checks passed!` (`0` errors across `src`, `tests`, `pages`, `app.py`)
- **Streamlit AppTest:** `app.py` and all 14 multipage views pass with **0 exceptions**
- **Deterministic Financial Checks:**
  - 5 BTC Market Buy: Avg Exec `$100,160.00`, Gross `$500,800.00`, Slippage `16 bps` (`$800.00`), Fee `0.10%` (`$500.80`), Total Cost `$501,300.80` ✓
  - Exchange A vs B (10 BTC): Exchange A `$1,003,002.00` vs Exchange B `$1,002,301.20` (`$700.80` cheaper) ✓

## Live Deployment QA (`https://quantdepth.streamlit.app`)

Verified in a fresh incognito headless browser session (`1440×900`):
- **HTTP & Frame Load:** Loads cleanly inside Streamlit Cloud (`https://quantdepth.streamlit.app/~/+/`) with **0 Streamlit exceptions**.
- **Public Access:** Accessible without requiring repository owner login.
- **Verified Pages on Live App:** Landing (`app.py`), `Liquidity Intelligence`, and `Execution Simulator` verified with populated KPIs, L2 depth charts, and fill-by-fill ledgers (`0` exceptions).
- **Important Post-Rename Observation:** As of `2026-12-22 18:23 UTC`, the live container at `https://quantdepth.streamlit.app` was still serving the **pre-rename `CryptoQuant` build (`74aa6ed`)** (`HAS QuantDepth: False`, `HAS CryptoQuant: True`, `EXCEPTIONS: 0`). Renaming the GitHub repository requires a manual **Reboot / Manage App** refresh in Streamlit Community Cloud so the container pulls commit `28191f4+` from `VinayKumar2320/QuantDepth`.

## Exchange Connectivity Results (Verified Locally, Dec 22, 2026)

| Exchange | Public Endpoint | Status | BTC/USD Check | Latency |
|---|---|---|---|---:|
| Coinbase Advanced | `api.coinbase.com` | Connected | Bid `$45,090.04` / Ask `$45,090.05` (10+10 L2, 24 candles) | `197.83 ms` |
| Kraken | `api.kraken.com` | Connected | Bid `$45,087.90` / Ask `$45,088.00` (10+10 L2) | `140.08 ms` |
| Bitstamp | `www.bitstamp.net` | Connected | Bid `$45,099.08` / Ask `$45,099.09` (10+10 L2) | `125.86 ms` |
| Binance.US | `api.binance.us` | Connected | Bid `$45,106.84` / Ask `$45,107.30` (10+10 L2) | `639.98 ms` |

*Note: Cloud hosting IPs may encounter different exchange rate-limit or geographic policies than local residential IPs; unavailable live feeds surface explicit errors and never silently substitute synthetic data.*

## Security & Privacy Audit

- **Secrets / Tokens / Keys:** None found in tracked history or working tree.
- **Private Interview Documents:** Excluded via `.gitignore` (`docs/INTERVIEW_GUIDE.md`, `docs/DEMO_SCRIPT.md`, `docs/JOB_ALIGNMENT.md`).
- **Runtime Hygiene:** `.venv/`, `.env`, `.streamlit/secrets.toml`, `*.db`, runtime caches, coverage caches, and temporary reports are excluded via `.gitignore`.
- **Hardcoded Paths:** Zero hardcoded `/Users/...` or local filesystem paths in tracked code or docs.
- **Session Isolation:** Per-session `portfolio_ledger`, temporary SQLite DB (`tempfile.gettempdir()/quantdepth_sessions/<id>/quantdepth.db`), and isolated export directory. Uploaded TCA CSVs stay strictly in memory (10 MB cap) and never hit disk.
- **Safety Boundary:** Strictly read-only public market data. Zero trading, wallet, or credential code.

## Known Limitations

- Snapshot-only execution simulation (no queue-position or iceberg modeling).
- REST polling with bounded TTL cache (`max_cache_entries=128`), no continuous WebSocket L2 daemon.
- Historical L2 order book depth is unavailable from free public REST APIs; volume-based regime proxies are explicitly labeled.
- Cloud-local SQLite storage is ephemeral and resets on session/container restart.
- Offline Demonstration Mode uses deterministic synthetic data (prominently badged throughout the UI).

## Recovery & Redeployment Instructions (Manual Action Required)

To update the live container at `https://quantdepth.streamlit.app` from `74aa6ed` (`CryptoQuant`) to `28191f4+` (`QuantDepth`):
1. Open **`https://share.streamlit.io/`** while signed in as `VinayKumar2320`.
2. Locate the `quantdepth.streamlit.app` deployment and click **⋮ → Reboot app**.
3. If the reboot still pulls the old name, click **⋮ → Settings → General** and verify/reconnect:
   - **Repository:** `VinayKumar2320/QuantDepth`
   - **Branch:** `main`
   - **Main file path:** `app.py`
   - **Python version (Advanced settings):** `3.12`
4. Hard-refresh `https://quantdepth.streamlit.app` and confirm the sidebar displays **`📊 QuantDepth`**.
