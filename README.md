# QuantDepth

### Crypto Market Liquidity & Trade Execution Intelligence Platform

*Understand market liquidity. Measure execution costs. Optimize simulated trade execution.*

[![Live Demo](https://img.shields.io/badge/Live%20Demo-QuantDepth-FF4B4B?logo=streamlit&logoColor=white)](https://quantdepth.streamlit.app)
[![CI](https://github.com/VinayKumar2320/QuantDepth/actions/workflows/ci.yml/badge.svg)](https://github.com/VinayKumar2320/QuantDepth/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-22d3ee?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.40%2B-FF4B4B?logo=streamlit&logoColor=white)
![Coverage 90%](https://img.shields.io/badge/coverage-90%25%20(excl.%20src%2Fapi)-10b981)
![License MIT](https://img.shields.io/badge/license-MIT-blue)

**Live Application:** https://quantdepth.streamlit.app  
**GitHub Repository:** https://github.com/VinayKumar2320/QuantDepth

> **Disclaimer:** QuantDepth is an independent analytical and educational project. It is not affiliated with any cryptocurrency exchange or commercial analytics provider. It does not execute real trades or provide investment advice.

![QuantDepth Executive Overview (Offline Demonstration — Synthetic Data)](screenshots/01_executive_overview.png)

---

## Why QuantDepth?

Cryptocurrency liquidity is fragmented across independent exchanges with differing spreads, order-book depths, fee schedules, and quote currencies (`USD` ≠ `USDT` ≠ `USDC`). Headline ticker prices hide book-walking slippage, partial fills, stale quotes, and transaction-cost drag.

QuantDepth provides a unified, read-only dark-terminal workspace for analyzing multi-exchange liquidity, simulating realistic trade execution, running arrival-price Transaction Cost Analysis (TCA), monitoring simulated portfolio risk, backtesting strategies net of costs, and classifying market data anomalies.

## Key Features (14 Implemented Modules)

| # | Module | Key Capabilities |
|---:|---|---|
| 1 | **Executive Overview** | Cross-exchange spreads, depth windows, lowest-cost venue, simulated P&L, baseline backtest & anomaly alerts |
| 2 | **Live Market Intelligence** | Concurrent quotes, OHLCV candlesticks, cumulative VWAP, rolling 24/7 volatility & trade tape |
| 3 | **Liquidity Intelligence** | L2 depth at ±5/10/25/50/100 bps, spread bps, imbalance, concentration & price impact estimates |
| 4 | **Trade Execution Simulator** | Exact `Decimal` L2 book-walking, market/limit orders, partial fills & disjoint cost waterfall |
| 5 | **Exchange Comparison** | Editable venue fee tiers with strict full-fill-first ranking on identical order sizes |
| 6 | **Smart Order Routing** | Greedy fee-adjusted L2 routing vs single-venue & equal-split baselines (excludes stale/crossed/FX-mismatched books) |
| 7 | **Transaction Cost Analysis** | Backward-only `pd.merge_asof` arrival benchmarks, effective/realized spread, IS, opportunity cost & diagnostics |
| 8 | **Portfolio & Risk** | Weighted-average cost accounting, gross/net exposure, HHI, Historical VaR/CVaR, Sharpe/Sortino, correlations & 8 stress tests |
| 9 | **Strategy Backtesting** | 8 strategies, next-open execution (`shift(1)`), fee × slippage sensitivity heatmap & chronological walk-forward |
| 10 | **Market Regime Analysis** | Rolling volatility, trend efficiency ratio & explicitly labeled volume-proxy liquidity regimes |
| 11 | **Anomaly Detection** | Rolling Z-score, MAD, gaps, stale feeds, crossed books, duplicates, negative qty & optional Isolation Forest |
| 12 | **Reports & Exports** | One-click 13-sheet Excel workbook (live formulas & charts), PDF report, CSV & JSON exports |
| 13 | **System Health & SQL** | Exchange connectivity, cache hit rate, session-isolated SQLite stats & 9 interactive SQL queries |
| 14 | **Methodology** | Exact formulas, timing conventions, quote-currency separation & disclaimers |

## Supported Exchanges

All integrations use **public, unauthenticated, read-only REST APIs** (no API keys, no wallets, no real trading):

- **Coinbase Advanced** (`api.coinbase.com`)
- **Kraken** (`api.kraken.com`)
- **Bitstamp** (`www.bitstamp.net`)
- **Binance.US** (`api.binance.us`)
- **Offline Demonstration Mode** (Default): 3 deterministic synthetic venues (`demo_alpha`, `demo_beta`, `demo_gamma`) so every page works cleanly even offline or if cloud IPs face exchange rate limits.

## System Architecture

```mermaid
flowchart TD
    A["Public Exchanges<br/>(Coinbase, Kraken, Bitstamp, Binance.US)"] --> B["Read-Only Async HTTPX Adapters<br/>(Retries, Exponential Backoff, HTTP 429)"]
    D["Deterministic Offline Demo Data<br/>(Default Mode — Synthetic)"] --> C
    B --> C["Concurrent Ingestion & Bounded TTL Cache<br/>(max 128 entries)"]
    C --> E["Pydantic v2 Validation & Normalization<br/>(USD / USDT / USDC Separation)"]
    E --> F["Session-Isolated SQLite (WAL) + Parquet"]
    E --> G["Quantitative Analytics Core<br/>(Decimal, NumPy, Pandas, SciPy, scikit-learn)"]
    G --> H["Streamlit Cloud Dashboard (14 Pages)"]
    G --> I["Optional FastAPI REST Service (21 Endpoints)"]
    G --> J["Excel (13 Sheets), PDF, CSV & JSON"]
```

## Quantitative Highlights

**Deterministic 5 BTC Market Buy Validation (`src/execution/simulator.py`):**
- Ask ladder: `1 BTC @ $100,000`, `2 BTC @ $100,100`, `3 BTC @ $100,300`
- Output: **Filled** `5 BTC` (`0` unfilled) • **Avg Exec** `$100,160.00` • **Gross Value** `$500,800.00` • **Slippage** `16 bps` (`$800.00`) • **Fee (0.10%)** `$500.80` • **Total Cost** `$501,300.80`

**Fee-Adjusted Exchange Comparison (10 BTC Buy):**
- Exchange A (`$100,200`, `0.10%` fee): `$1,003,002.00`
- Exchange B (`$100,080`, `0.15%` fee): `$1,002,301.20` → **`$700.80` cheaper** despite the higher fee rate

## Screenshots (Offline Demonstration Mode — Synthetic Data)

| Liquidity Intelligence | Trade Execution Simulator |
| :---: | :---: |
| ![Liquidity Intelligence](screenshots/03_liquidity_intelligence.png) | ![Trade Execution Simulator](screenshots/04_execution_simulator.png) |

| Transaction Cost Analysis | Strategy Backtesting |
| :---: | :---: |
| ![Transaction Cost Analysis](screenshots/07_transaction_cost_analysis.png) | ![Strategy Backtesting](screenshots/09_strategy_backtesting.png) |

| Portfolio & Risk | Anomaly Detection |
| :---: | :---: |
| ![Portfolio & Risk](screenshots/08_portfolio_risk.png) | ![Anomaly Detection](screenshots/11_anomaly_detection.png) |

## Technology Stack

- **Frontend:** Streamlit (Python 3.12), Plotly, custom dark-terminal CSS
- **Analytics:** Python `Decimal`, Pandas, NumPy, SciPy, scikit-learn
- **Market Data:** Async `httpx` public REST adapters with bounded TTL caching (no WebSocket daemon)
- **Storage & Reporting:** SQLite (`WAL` mode, parameterized queries), Apache Parquet/PyArrow, OpenPyXL, ReportLab
- **Optional API:** FastAPI + Pydantic v2 (21 endpoints, OpenAPI)
- **Quality & DevOps:** Pytest, pytest-cov, Ruff, GitHub Actions CI, Docker Compose

## Project Structure

```text
QuantDepth/
├── app.py                   # Streamlit multipage entrypoint
├── pages/                   # 14 interactive terminal views
├── src/                     # Modular analytics, adapters, storage, reporting & FastAPI
│   ├── analytics/           # Returns, rolling vol, cross-venue deviations
│   ├── anomalies/           # Z-score, MAD, gap/stale/crossed/duplicate & Isolation Forest
│   ├── api/                 # Optional 21-endpoint FastAPI REST service
│   ├── backtesting/         # 8 zero-look-ahead strategies, sensitivity & walk-forward
│   ├── config/              # Pydantic settings & 24/7 annualization constants
│   ├── exchanges/           # Read-only Coinbase, Kraken, Bitstamp, Binance.US adapters
│   ├── execution/           # Exact Decimal L2 simulator & exchange comparator
│   ├── ingestion/           # Concurrent fetcher, bounded TTL cache & offline demo data
│   ├── liquidity/           # Spread, depth windows, imbalance & price impact
│   ├── models/              # Validated Pydantic v2 schemas
│   ├── portfolio/           # Weighted-average cost ledger
│   ├── regimes/             # Volatility, trend & volume-proxy regimes
│   ├── reporting/           # 13-sheet Excel & PDF report generators
│   ├── risk/                # VaR/CVaR, Sharpe/Sortino, correlations & 8 stress tests
│   ├── routing/             # Greedy fee-adjusted Smart Order Router
│   ├── storage/             # SQLite manager, Parquet store & 9 SQL queries
│   ├── tca/                 # Backward-only merge_asof TCA & diagnostic engine
│   └── utils/               # Decimal helpers, formula/path safety & shared terminal UI
├── data/sample/             # Deterministic synthetic CSV sample datasets
├── notebooks/               # 7 research notebooks
├── tests/                   # Unit, integration & Streamlit AppTest suites
├── benchmarks/              # Reproducible performance benchmark suite
├── docs/                    # Architecture, methodology, SQL, API, deployment & reports
├── screenshots/             # Genuine 1440×900 application screenshots
├── Dockerfile & docker-compose.yml
├── requirements.txt         # Lean Streamlit Cloud production dependencies
└── requirements-dev.txt     # Optional FastAPI + dev/test/lint tooling
```

## Local Installation & Docker

```bash
git clone https://github.com/VinayKumar2320/QuantDepth.git
cd QuantDepth
python3.12 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

# Launch Streamlit dashboard (standalone; defaults to Offline Demonstration Mode)
streamlit run app.py --server.port=8501

# Optional FastAPI service (http://127.0.0.1:8000/docs)
uvicorn src.api.main:app --host 127.0.0.1 --port 8000 --reload
```

Docker Compose:
```bash
docker compose up --build -d
docker compose down
```

## Testing & Verified Benchmarks

```bash
pytest --cov=src --cov-report=term-missing   # 55 passed, 90% coverage (excl. src/api/*)
ruff check src tests pages app.py            # All checks passed
python -m benchmarks.run_benchmarks
```

Measured on Apple Silicon (`Darwin 25.6.0 arm64`, Python `3.12.16`):

| Workload | Median Runtime | Peak Memory |
|---|---:|---:|
| Returns + Rolling Vol (1,000,000 records) | **23.10 ms** | 39.11 MB |
| Market Buy Simulation (100 / 1,000 / 10,000 L2 levels) | **2.25 / 22.51 / 253.46 ms** | 0.07 / 0.63 / 6.33 MB |
| Multi-Exchange Comparison (3 venues) | **4.52 ms** | 0.08 MB |
| Smart Order Routing (3 venues) | **6.19 ms** | 0.11 MB |
| Backtest MA Crossover (1,000 bars) | **31.07 ms** | 0.31 MB |
| Excel 13-Sheet Workbook / PDF Report | **135.94 / 60.15 ms** | 2.55 / 0.60 MB |

Full reports: [docs/TESTING_REPORT.md](docs/TESTING_REPORT.md) • [docs/PERFORMANCE_REPORT.md](docs/PERFORMANCE_REPORT.md) • [docs/DEPLOYMENT_REPORT.md](docs/DEPLOYMENT_REPORT.md).

## Security, Privacy & Limitations

- **Zero credentials & read-only:** No API keys, wallets, deposits, or live execution endpoints.
- **Session isolation:** Per-session portfolio ledger, temporary SQLite DB, and export directory. Uploaded TCA CSVs are processed strictly in memory (10 MB limit) and never persisted. Do **not** upload confidential records to the public demo.
- **Input & export safety:** Parameterized SQL only, spreadsheet formula-injection escaping (`sanitize_excel_cell`), and path-traversal protection (`resolve_safe_path`).
- **Known Limitations:** Snapshot-based execution simulation (no queue-position modeling), REST polling rather than WebSocket streaming, volume-based liquidity proxy when historical L2 depth is unavailable, ephemeral cloud SQLite storage, and synthetic datasets in Offline Demonstration Mode.

## Future Roadmap (Not Yet Implemented)

- Continuous public WebSocket L2 snapshot collector for historical depth archives
- Passive limit-order queue-position and fill-probability modeling
- Multi-currency FX conversion curves with explicit stablecoin basis tracking
- Separately hosted FastAPI service with API rate limiting

## Author

**Vinay Kumar** — M.S. Computer Science, New York University  
GitHub: [https://github.com/VinayKumar2320](https://github.com/VinayKumar2320) • Portfolio: [https://vinaykumarmd23.netlify.app/](https://vinaykumarmd23.netlify.app/)

*Independent educational & research project. Not affiliated with any exchange or commercial analytics provider. No real users, trading volume, or profitability claims.*
