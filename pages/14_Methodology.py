"""Page 14: Methodology & Documentation."""

import streamlit as st
from src.utils.ui import apply_terminal_layout

st.set_page_config(page_title="Methodology | CryptoQuant", page_icon="📚", layout="wide")
apply_terminal_layout(
    "Methodology & Documentation",
    "Exact quantitative formulas, timing conventions, data disclaimers & system limitations",
)

st.markdown(
    """
### 1. Market Microstructure Formulas
- **Mid-Price:** `Mid = (Best Ask + Best Bid) / 2`
- **Absolute Spread:** `Spread = Best Ask − Best Bid`
- **Relative Spread (bps):** `Spread BPS = (Best Ask − Best Bid) / Mid × 10,000`
- **Order Book Imbalance:** `Imbalance = (Bid Vol − Ask Vol) / (Bid Vol + Ask Vol)` over identical bps windows (`±5, ±10, ±25, ±50, ±100 bps`).

### 2. Trade Execution & Cost Decomposition (No Double-Counting)
- **Exact Decimal Arithmetic:** All fills, prices, notionals, fees, and slippage use Python `Decimal`.
- **Market Buy:** Walks ask levels from lowest to highest price.
- **Market Sell:** Walks bid levels from highest to lowest price.
- **Limit Orders:** Only immediately executable liquidity within the limit price is simulated; passive fills are never assumed without queue-position data.
- **Average Execution Price:** `Σ(Fill Price × Fill Qty) / Σ(Fill Qty)`.
- **Buy Slippage (bps):** `(Avg Exec − Benchmark) / Benchmark × 10,000`.
- **Sell Slippage (bps):** `(Benchmark − Avg Exec) / Benchmark × 10,000`.
- **Fees:** `Executed Notional × Fee Rate`.
- **Disjoint Decomposition vs Mid:** `Total Friction = Half-Spread Cost + Book-Walking Cost + Trading Fees`.

### 3. Quote Currency Separation
`USD`, `USDT`, and `USDC` are **never** treated as interchangeable quote currencies. Smart order routing and venue comparisons enforce quote-currency compatibility.

### 4. Transaction Cost Analysis (TCA)
- Arrival-price benchmarks use **backward-only** `pd.merge_asof(..., direction='backward')` so only quotes observed at or before order submission are used.
- Post-trade realized spread uses nearest valid quote at `+60s` horizon.
- Automated diagnostics report **observed evidence, candidate explanations, and alternative hypotheses** — never unproven causal claims.

### 5. Quantitative Risk (24/7 Crypto Annualization)
- Annualization uses 365 days/year (`1d=365`, `4h=2,190`, `1h=8,760`).
- Historical VaR and Expected Shortfall (CVaR) are non-parametric empirical tail quantiles.
- Zero-volatility or insufficient-sample metrics display `N/A` rather than fabricated numbers.

### 6. Backtesting & Look-Ahead Prevention
- Signals computed at bar `t` close are shifted forward (`shift(1)`) and executed at bar `t+1` **open**.
- Entry and exit fees plus adverse slippage apply on every simulated fill.
- Walk-forward validation uses strict chronological Train / Validation / Test splits; the final test set is never used for parameter selection.

### 7. Safety & Disclaimers
- Read-only public exchange market data only (Coinbase, Kraken, Bitstamp, Binance.US).
- Zero API keys, zero wallet connections, zero real orders, zero deposits.
- Offline Demonstration Mode uses deterministic synthetic datasets and is prominently labeled throughout the UI.
- Historical backtests do not guarantee future performance.
"""
)
