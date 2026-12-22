# CryptoQuant — Multi-Exchange Cryptocurrency Liquidity, Trade Execution & Quantitative Risk Intelligence Platform

[![CI](https://github.com/VinayKumar2320/CryptoQuant/actions/workflows/ci.yml/badge.svg)](https://github.com/VinayKumar2320/CryptoQuant/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-22d3ee?logo=python&logoColor=white)
![Coverage 90%](https://img.shields.io/badge/coverage-90%25%20(excl.%20src%2Fapi)-10b981)
![License MIT](https://img.shields.io/badge/license-MIT-blue)

> **Disclaimer:** CryptoQuant is an independent quantitative research and simulated execution platform. It is not affiliated with CryptoQuant.com or any cryptocurrency exchange. It does not execute real trades or provide investment advice.

**CryptoQuant** helps quantitative researchers and trading analysts answer the questions that top-of-book tickers hide: *Where is real L2 liquidity? What will a large order actually cost after book-walking and fees? Why did an order slip or partially fill? Does a strategy survive realistic transaction costs? And is a sudden price jump a real market move or a data feed defect?*

![CryptoQuant Executive Overview (Offline Demonstration — Synthetic Data)](screenshots/01_executive_overview.png)

---

## Business Problem

Cryptocurrency liquidity is fragmented across independent venues with different spreads, order-book depths, fee tiers, and quote currencies (`USD` ≠ `USDT` ≠ `USDC`). Comparing exchanges on headline prices alone leads to underestimated slippage, hidden partial fills, poor routing choices, and distorted backtests.

CryptoQuant unifies public market data ingestion, exact `Decimal`-precision execution simulation, arrival-price Transaction Cost Analysis (TCA), portfolio risk analytics, zero-look-ahead backtesting, and market anomaly classification inside a single dark-terminal workspace.

## Core Capabilities (14 Interactive Pages)

| Module | What It Does |
|---|---|
| **Executive Overview** | Cross-exchange spread, depth, lowest-cost venue, simulated P&L, baseline backtest & anomaly alerts |
| **Live Market Intelligence** | Concurrent quotes, OHLCV candlesticks, cumulative VWAP, rolling 24/7 volatility & trade tape |
| **Liquidity Intelligence** | L2 depth at ±5/10/25/50/100 bps, spread bps, imbalance, concentration & price impact estimates |
| **Trade Execution Simulator** | Exact `Decimal` L2 book-walking, market/limit orders, partial fills & disjoint cost waterfall |
| **Exchange Comparison** | Editable venue fee tiers with full-fill-first ranking across identical order sizes |
| **Smart Order Routing** | Greedy fee-adjusted L2 routing vs single-venue and equal-split baselines (excludes stale/crossed/FX-mismatched books) |
| **Transaction Cost Analysis** | Backward-only `pd.merge_asof` arrival benchmarks, effective/realized spread, IS, opportunity cost & diagnostics |
| **Portfolio & Risk** | Weighted-average cost P&L, gross/net exposure, HHI, Historical VaR/CVaR, Sharpe/Sortino, correlations & 8 stress tests |
| **Strategy Backtesting** | 8 strategies, next-open execution (`shift(1)`), fee × slippage heatmap & chronological train/val/test walk-forward |
| **Market Regime Analysis** | Rolling volatility, trend efficiency ratio & explicitly labeled volume-proxy liquidity regimes |
| **Anomaly Detection** | Rolling Z-score, MAD, gaps, stale feeds, crossed books, duplicates, negative qty & optional Isolation Forest |
| **Reports & Exports** | One-click 13-sheet Excel workbook (live formulas & charts), PDF report, CSV & JSON exports |
| **System Health & SQL** | Connectivity matrix, cache stats, per-session SQLite counts & 9 interactive analytical SQL queries |
| **Methodology** | Exact formulas, timing conventions, quote-currency separation & disclaimers |

## Architecture & Data Flow

```mermaid
flowchart TD
    A["Public Exchanges<br/>(Coinbase, Kraken, Bitstamp, Binance.US)"] --> B["Read-Only Async HTTPX Adapters<br/>(Retries, Backoff, HTTP 429)"]
    D["Deterministic Offline Demo Data<br/>(Default Mode — Synthetic)"] --> C
    B --> C["Concurrent Ingestion & Bounded TTL Cache<br/>(max 128 entries)"]
    C --> E["Pydantic v2 Validation & Normalization<br/>(USD / USDT / USDC Separation)"]
    E --> F["Session-Isolated SQLite (WAL) + Parquet"]
    E --> G["Quantitative Analytics Core<br/>(Decimal, NumPy, Pandas, SciPy, scikit-learn)"]
    G --> H["Streamlit Terminal (14 Pages)"]
    G --> I["Optional FastAPI REST API (21 Endpoints)"]
    G --> J["Excel (13 Sheets), PDF, CSV & JSON"]
```

## Deterministic Financial Validation Examples

**5 BTC Market Buy (`src/execution/simulator.py`):**
- Order book asks: `1 BTC @ $100,000`, `2 BTC @ $100,100`, `3 BTC @ $100,300`
- Result: **Filled** `5 BTC` (`0` unfilled) • **Avg Exec** `$100,160.00` • **Gross Notional** `$500,800.00` • **Slippage vs Best Ask** `16 bps` (`$800.00`) • **Fee (0.10%)** `$500.80` • **Total Cost** `$501,300.80`

**Multi-Exchange Comparison (10 BTC Buy):**
- Exchange A (`$100,200`, `0.10%` fee): `$1,003,002.00`
- Exchange B (`$100,080`, `0.15%` fee): `$1,002,301.20` → **`$700.80` cheaper** despite higher fee rate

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

## Measured Benchmarks (Apple Silicon M1 Pro, Python 3.12.16)

| Workload | Median Runtime | Peak Memory |
|---|---:|---:|
| Returns + Rolling Vol (1,000,000 records) | **23.10 ms** | 39.11 MB |
| Market Buy Simulation (100 / 1,000 / 10,000 L2 levels) | **2.25 / 22.51 / 253.46 ms** | 0.07 / 0.63 / 6.33 MB |
| Multi-Exchange Comparison (3 venues) | **4.52 ms** | 0.08 MB |
| Smart Order Routing (3 venues) | **6.19 ms** | 0.11 MB |
| Backtest MA Crossover (1,000 bars) | **31.07 ms** | 0.31 MB |
| Excel 13-Sheet Workbook / PDF Report | **135.94 / 60.15 ms** | 2.55 / 0.60 MB |

Full methodology & raw JSON: [docs/PERFORMANCE_REPORT.md](docs/PERFORMANCE_REPORT.md).

## Tech Stack

- **UI & Visualization:** Streamlit, Plotly, Custom dark-terminal CSS
- **Analytics:** Python 3.12, `Decimal`, Pandas, NumPy, SciPy, scikit-learn
- **Market Data:** Async `httpx` direct public REST adapters (Coinbase Advanced, Kraken, Bitstamp, Binance.US) with TTL caching (no WebSocket daemon)
- **Storage & Reporting:** SQLite (`WAL` mode, parameterized SQL), Apache Parquet/PyArrow, OpenPyXL, ReportLab
- **Optional API:** FastAPI + Pydantic v2 (21 endpoints, OpenAPI)
- **Quality:** Pytest, pytest-cov, Ruff, GitHub Actions CI, Docker Compose

## Quickstart

```bash
git clone https://github.com/VinayKumar2320/CryptoQuant.git
cd CryptoQuant
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

# Launch Streamlit dashboard (standalone; defaults to Offline Demonstration Mode)
streamlit run app.py --server.port=8501

# Optional FastAPI backend (http://127.0.0.1:8000/docs)
uvicorn src.api.main:app --host 127.0.0.1 --port 8000 --reload
```

### Tests, Linting & Docker

```bash
pytest --cov=src --cov-report=term-missing   # 55 passed, 90% coverage (excl. src/api/*)
ruff check src tests pages app.py            # All checks passed
docker compose up --build -d                 # Optional containerized stack
```

## Security & Known Limitations

- **Read-only public feeds only:** Zero API keys, zero wallets, zero deposits, zero live trading.
- **Session isolation:** Per-session `portfolio_ledger`, temporary SQLite DB, and export directory. Uploaded TCA CSVs are processed strictly in memory (10 MB limit) and never persisted. Do **not** upload confidential records to public demos.
- **Formula & path safety:** Spreadsheet formula-injection escaping (`sanitize_excel_cell`), path-traversal protection (`resolve_safe_path`), parameterized SQL queries only.
- **Limitations:** Snapshot-only execution simulation (no queue-position modeling), REST polling rather than WebSocket streaming, volume-based liquidity proxy when historical L2 snapshots are unavailable, and ephemeral cloud SQLite storage. See [docs/SECURITY.md](docs/SECURITY.md).

## Documentation

- [Architecture](docs/ARCHITECTURE.md) • [Quantitative Methodology](docs/QUANTITATIVE_METHODOLOGY.md) • [SQL Analytics](docs/SQL_ANALYTICS.md)
- [API Reference](docs/API_REFERENCE.md) • [Deployment](docs/DEPLOYMENT.md) • [Security & Limitations](docs/SECURITY.md)
- [Testing Report](docs/TESTING_REPORT.md) • [Performance Report](docs/PERFORMANCE_REPORT.md)
- `notebooks/` — 7 research notebooks (`01_market_microstructure.ipynb` – `07_market_anomaly_detection.ipynb`)

## Author

**Vinay Kumar** — M.S. Computer Science, New York University  
GitHub: [https://github.com/VinayKumar2320](https://github.com/VinayKumar2320) • Portfolio: [https://vinaykumarmd23.netlify.app/](https://vinaykumarmd23.netlify.app/)

*Independent research & simulation project. No real customers, real trading volume, institutional adoption, or guaranteed profitability is claimed.*
