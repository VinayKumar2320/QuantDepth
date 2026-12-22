# CryptoQuant — System Architecture

## Logical Architecture

```mermaid
flowchart TD
    A["Public Cryptocurrency Exchanges<br/>(Coinbase, Kraken, Bitstamp, Binance.US)"] --> B["Exchange Adapter Layer<br/>(Read-Only Async HTTPX + Retries/Backoff)"]
    D["Deterministic Offline Demo Generator<br/>(Seed-Locked Synthetic Data)"] --> C
    B --> C["Concurrent Ingestion & TTL Cache<br/>(MarketDataService)"]
    C --> E["Pydantic Validation & Normalization<br/>(USD / USDT / USDC Separation)"]
    E --> F["Local Storage<br/>(SQLite WAL + Apache Parquet)"]
    E --> G["Quantitative Analytics Core<br/>(Decimal + NumPy + Pandas + SciPy)"]
    G --> H1["Liquidity Engine"]
    G --> H2["Execution Simulator"]
    G --> H3["Smart Order Routing"]
    G --> H4["TCA Engine<br/>(Backward merge_asof)"]
    G --> H5["Portfolio & Risk Engine"]
    G --> H6["Backtesting & Regimes"]
    G --> H7["Anomaly Detection"]
    H1 & H2 & H3 & H4 & H5 & H6 & H7 --> I["FastAPI REST Service<br/>(21 Endpoints, OpenAPI)"]
    H1 & H2 & H3 & H4 & H5 & H6 & H7 --> J["Streamlit Dark Terminal<br/>(14 Multipage Views)"]
    H1 & H2 & H3 & H4 & H5 & H6 & H7 --> K["Reporting Engine<br/>(13-Sheet Excel, PDF, CSV, JSON)"]
```

## Key Design Principles

1. **Strict separation of concerns**: Financial calculation modules (`src/liquidity`, `src/execution`, `src/routing`, `src/tca`, `src/portfolio`, `src/risk`, `src/backtesting`, `src/regimes`, `src/anomalies`) have zero dependencies on Streamlit, FastAPI, or live network I/O.
2. **Read-only safety boundary**: Exchange adapters call only public, unauthenticated REST endpoints. No API keys, wallets, deposits, or live order endpoints exist anywhere.
3. **Explicit data provenance**: Every quote, order book, trade, and candle carries a `data_source` (`live`, `cached`, `historical`, `synthetic`). Unavailable live venues never silently fall back to synthetic data.
4. **Standalone UI + optional API**: Streamlit calls the Python engines directly (no separate backend required during interviews), while FastAPI exposes the identical engines over REST with OpenAPI docs.
5. **Exact decimal precision**: Spread, mid-price, book-walking fills, fees, slippage, and portfolio weighted-average cost accounting use Python `Decimal`.
