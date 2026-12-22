# FastAPI REST API Reference

Start the backend:
```bash
.venv/bin/uvicorn src.api.main:app --host 127.0.0.1 --port 8000 --reload
```
Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/v1/health` | Service uptime, DB size, table counts, cache hit rate |
| GET | `/api/v1/exchanges` | Exchange connectivity status & latency (`?mode=offline|live`) |
| GET | `/api/v1/markets` | Supported assets, symbols, and strategies |
| GET | `/api/v1/market/overview` | Cross-exchange quotes, spreads, and median deviations |
| GET | `/api/v1/market/orderbook` | Normalized L2 order book snapshot |
| GET | `/api/v1/market/history` | Historical OHLCV candles |
| GET | `/api/v1/liquidity/metrics` | Depth windows, imbalance, concentration, impact |
| GET | `/api/v1/liquidity/compare` | Multi-exchange liquidity comparison |
| POST | `/api/v1/execution/simulate` | Simulate market or limit order on one venue |
| POST | `/api/v1/execution/compare` | Rank venues on identical order size |
| POST | `/api/v1/execution/route` | Greedy fee-adjusted Smart Order Routing simulation |
| POST | `/api/v1/tca/analyze` | Arrival-price TCA analysis & diagnostics |
| POST | `/api/v1/portfolio/analyze` | Simulated portfolio exposure & P&L |
| POST | `/api/v1/risk/calculate` | VaR, CVaR, Sharpe, Sortino, Max Drawdown |
| POST | `/api/v1/risk/stress-test` | Standardized market, liquidity, fee & outage shocks |
| POST | `/api/v1/backtest/run` | Single-strategy zero-look-ahead backtest |
| POST | `/api/v1/backtest/compare` | Multi-strategy comparison net of fees & slippage |
| POST | `/api/v1/regimes/analyze` | Strategy performance by volatility & trend regime |
| GET | `/api/v1/anomalies` | Run detection across all 7 deterministic scenarios |
| POST | `/api/v1/anomalies/detect` | Detect anomalies on selected scenario & threshold |
| POST | `/api/v1/reports/generate` | Generate Excel, PDF, or JSON research package |
