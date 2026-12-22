# Quantitative Methodology

This document consolidates the formulas used across CryptoQuant's core modules (`MARKET_MICROSTRUCTURE`, `EXECUTION_SIMULATION`, `TRANSACTION_COST_ANALYSIS`, `RISK_METHODOLOGY`, and `BACKTESTING_METHODOLOGY`).

## 1. Market Microstructure (`src/liquidity/engine.py`)
- **Mid-Price:** $\text{Mid} = \frac{\text{Best Ask} + \text{Best Bid}}{2}$
- **Absolute Spread:** $\text{Spread} = \text{Best Ask} - \text{Best Bid}$
- **Relative Spread (bps):** $\text{Spread}_{\text{bps}} = \frac{\text{Best Ask} - \text{Best Bid}}{\text{Mid}} \times 10{,}000$
- **Order Book Depth:** Sum of base quantity and quote notional within $\pm w$ bps ($w \in \{5, 10, 25, 50, 100\}$) of reference price.
- **Order Book Imbalance:** $\text{Imb}_w = \frac{V_{\text{bid}, w} - V_{\text{ask}, w}}{V_{\text{bid}, w} + V_{\text{ask}, w}} \in [-1, 1]$

## 2. Trade Execution Simulation (`src/execution/simulator.py`)
- Market buy consumes asks lowest-to-highest; market sell consumes bids highest-to-lowest.
- Limit orders stop once price exceeds limit; passive remainder is **never** assumed filled.
- **Average Execution Price:** $\bar{P} = \frac{\sum_i P_i Q_i}{\sum_i Q_i}$
- **Adverse Slippage (bps):** Buy $\frac{\bar{P} - B}{B} \times 10{,}000$; Sell $\frac{B - \bar{P}}{B} \times 10{,}000$.
- **Trading Fees:** $\text{Fees} = \text{Gross Notional} \times r_{\text{fee}}$
- **Disjoint Cost Decomposition vs Mid (no double-counting):**
  - Half-spread cost: $|\text{Best Top} - \text{Mid}| \times Q_{\text{exec}}$
  - Book-walking cost: $|\bar{P} - \text{Best Top}| \times Q_{\text{exec}}$
  - Total friction: Half-spread + Book-walking + Trading Fees

## 3. Multi-Exchange Comparison & Smart Order Routing
- Exchanges are ranked strictly separating **full fills** above **partial fills**.
- Buy orders minimize all-in purchase cost; sell orders maximize net proceeds.
- SOR (`src/routing/router.py`) sorts L2 levels globally by fee-adjusted effective price ($P \cdot (1 + r)$ for buys, $P \cdot (1 - r)$ for sells), excluding stale, crossed, or quote-currency-mismatched venues.

## 4. Transaction Cost Analysis (`src/tca/analyzer.py`)
- **Arrival price** uses backward-only `pd.merge_asof(..., direction="backward")` per `(exchange, asset)`.
- **Effective spread (bps):** $2 \cdot d \cdot \frac{\bar{P} - \text{Mid}_{\text{arr}}}{\text{Mid}_{\text{arr}}} \times 10{,}000$ ($d = +1$ buy, $-1$ sell).
- **Realized spread (bps):** $2 \cdot d \cdot \frac{\bar{P} - \text{Mid}_{\text{post}}}{\text{Mid}_{\text{arr}}} \times 10{,}000$ using nearest post-trade quote.
- **Implementation shortfall:** $d \cdot (\bar{P} - P_{\text{arr}}) \cdot Q_{\text{filled}} + \text{Fees}$.
- **Opportunity cost:** $d \cdot (\text{Mid}_{\text{post}} - P_{\text{arr}}) \cdot Q_{\text{unfilled}}$ when post-trade quote exists.

## 5. Risk Management (`src/risk/engine.py`)
- **24/7 Crypto Annualization:** $N = 365$ (daily), $2{,}190$ (4h), $8{,}760$ (1h), $525{,}600$ (1m).
- **Historical VaR ($\alpha$):** $-\text{Quantile}_{1-\alpha}(r)$
- **Expected Shortfall (CVaR):** $-\mathbb{E}[r \mid r \le -\text{VaR}_\alpha]$
- **Sharpe Ratio:** $\frac{\mathbb{E}[r - r_f]}{\sigma(r)} \sqrt{N}$ (returns `None` if $\sigma = 0$ or insufficient data).
- **Sortino Ratio:** Uses downside semi-deviation $\sqrt{\mathbb{E}[\min(0, r - r_f)^2]}$.
- **Max Drawdown:** $\min_t \frac{E_t - \max_{s \le t} E_s}{\max_{s \le t} E_s}$.

## 6. Strategy Backtesting (`src/backtesting/engine.py`)
- Signal computed at close of bar $t$ is shifted forward (`shift(1)`) and filled at **open of bar $t+1$**.
- Stop-loss checked conservatively before take-profit on intrabar low/high.
- Walk-forward validation uses strict chronological train / validation / test splits; the test set is never touched during parameter optimization.
