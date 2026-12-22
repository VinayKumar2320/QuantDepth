# Testing & Code Quality Report

All results below were freshly re-measured on `Darwin 25.6.0 (arm64)` with Python `3.12.16`.

## Summary
- **Pytest Suite:** `55 passed, 0 failed` in `14.03s` (`pytest --cov=src --cov-report=term-missing`)
- **Overall Source Coverage (`src/`, excluding `src/api/*` per `pyproject.toml`):** **90%** (`2,684` statements, `255` missed)
- **Ruff Lint Check:** `All checks passed!` (0 errors across `src`, `tests`, `pages`, `app.py`)
- **Streamlit UI Smoke Tests:** `app.py` and all 14 multipage views executed headlessly via `AppTest` with **0 exceptions**
- **Cloud Readiness Tests:** Bounded TTL cache eviction, automatic missing-directory creation, per-session SQLite isolation, and offline network independence all passing (`tests/unit/test_cloud_readiness.py`).
- **Deterministic Financial Validations:**
  - 5 BTC Market Buy (`asks`: 1@$100,000, 2@$100,100, 3@$100,300): Avg Exec `$100,160`, Gross `$500,800`, Slippage `16 bps` (`$800`), Fee `0.10%` (`$500.80`), Total Cost `$501,300.80`.
  - Exchange A vs B (10 BTC): Exchange A `$1,003,002.00` (0.10% fee), Exchange B `$1,002,301.20` (0.15% fee), Exchange B `$700.80` cheaper.

## Measured Coverage by Module

| Module | Statements | Missed | Coverage |
|---|---:|---:|---:|
| `src/config/settings.py` | 38 | 0 | **100%** |
| `src/exchanges/binance_us.py` | 57 | 0 | **100%** |
| `src/exchanges/bitstamp.py` | 58 | 0 | **100%** |
| `src/reporting/pdf_report.py` | 41 | 0 | **100%** |
| `src/storage/sql_queries.py` | 1 | 0 | **100%** |
| `src/models/schemas.py` | 265 | 2 | **99%** |
| `src/anomalies/detector.py` | 127 | 3 | **98%** |
| `src/backtesting/engine.py` | 301 | 7 | **98%** |
| `src/exchanges/coinbase.py` | 64 | 2 | **97%** |
| `src/liquidity/engine.py` | 111 | 3 | **97%** |
| `src/exchanges/kraken.py` | 79 | 4 | **95%** |
| `src/regimes/analyzer.py` | 40 | 2 | **95%** |
| `src/risk/engine.py` | 64 | 3 | **95%** |
| `src/storage/parquet_store.py` | 22 | 1 | **95%** |
| `src/ingestion/demo_data.py` | 199 | 12 | **94%** |
| `src/routing/router.py` | 104 | 6 | **94%** |
| `src/storage/database.py` | 99 | 6 | **94%** |
| `src/analytics/market_metrics.py` | 29 | 2 | **93%** |
| `src/portfolio/manager.py` | 100 | 8 | **92%** |
| `src/reporting/excel_report.py` | 152 | 16 | **89%** |
| `src/execution/simulator.py` | 152 | 21 | **86%** |
| `src/utils/ui.py` | 75 | 11 | **85%** |
| `src/exchanges/base.py` | 96 | 15 | **84%** |
| `src/tca/analyzer.py` | 121 | 24 | **80%** |
| `src/utils/helpers.py` | 94 | 35 | **63%** |
| `src/ingestion/manager.py` | 150 | 72 | **52%** |
| **TOTAL (`src/`, excl. `src/api/*`)** | **2,684** | **255** | **90%** |

## Coverage Scope Note
Per `pyproject.toml`, measured coverage excludes `src/api/*` (all 21 FastAPI endpoints are integration-tested via `TestClient` in `tests/integration/test_api_and_reporting.py`).

## Notebook Verification Note
All 7 notebooks in `notebooks/` had their Python code verified in-process without error. Real Jupyter ZMQ kernel execution (`nbclient`) is currently blocked inside the local sandbox environment due to socket binding restrictions; notebooks are standard `nbformat v4` and runnable locally via `jupyter lab`.
