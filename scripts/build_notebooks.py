"""Build and execute all 7 quantitative research Jupyter notebooks."""

from __future__ import annotations

from pathlib import Path

import nbformat
from nbclient import NotebookClient

NB_DIR = Path(__file__).resolve().parents[1] / "notebooks"
NB_DIR.mkdir(parents=True, exist_ok=True)


def _nb(cells: list[tuple[str, str]]) -> nbformat.NotebookNode:
    nb = nbformat.v4.new_notebook()
    nb.cells = [
        nbformat.v4.new_markdown_cell(src) if kind == "md" else nbformat.v4.new_code_cell(src)
        for kind, src in cells
    ]
    return nb


NOTEBOOKS: dict[str, list[tuple[str, str]]] = {
    "01_market_microstructure.ipynb": [
        ("md", "# 01 — Market Microstructure Analysis\n\nExplores bid-ask spreads, mid-prices, and cross-exchange deviations using CryptoQuant's deterministic offline dataset."),
        ("code", "import sys; sys.path.insert(0, '..')\nfrom src.ingestion import MarketDataService\nfrom src.analytics import compute_cross_exchange_deviations\nsvc = MarketDataService()\nquotes, _ = svc.fetch_quotes('BTC/USD', mode='offline')\ndev = compute_cross_exchange_deviations(quotes)\ndev"),
        ("code", "import plotly.express as px\nfig = px.bar(dev, x='exchange', y='spread_bps', title='BTC/USD Spread (bps) by Venue (Synthetic Demo)')\nfig.show()"),
    ],
    "02_order_book_liquidity.ipynb": [
        ("md", "# 02 — Order Book Liquidity & Depth\n\nAnalyzes L2 order book depth at ±5, ±10, ±25, ±50, ±100 bps windows, imbalance, and price impact."),
        ("code", "import sys; sys.path.insert(0, '..')\nfrom src.ingestion import generate_demo_order_book\nfrom src.liquidity import analyze_order_book, build_depth_curve_df\nob = generate_demo_order_book('demo_alpha', 'BTC/USD', 30)\nm = analyze_order_book(ob)\n{k: m[k] for k in ['spread_bps', 'depth_5bps_usd', 'depth_10bps_usd', 'imbalance_10bps']}"),
        ("code", "curve = build_depth_curve_df(ob)\ncurve.head(10)"),
    ],
    "03_trade_execution_simulation.ipynb": [
        ("md", "# 03 — Trade Execution Simulation\n\nReproduces the exact deterministic 5 BTC market buy validation example and compares execution across venues."),
        ("code", "import sys; sys.path.insert(0, '..')\nfrom decimal import Decimal\nfrom src.models import OrderBook, OrderBookLevel\nfrom src.execution import simulate_order_execution\nob = OrderBook(exchange='test', symbol='BTC/USD', bids=[OrderBookLevel(price=Decimal('99990'), quantity=Decimal('10'), side='bid')], asks=[OrderBookLevel(price=Decimal('100000'), quantity=Decimal('1'), side='ask'), OrderBookLevel(price=Decimal('100100'), quantity=Decimal('2'), side='ask'), OrderBookLevel(price=Decimal('100300'), quantity=Decimal('3'), side='ask')])\nres = simulate_order_execution(ob, 'buy', requested_quantity=5, fee_rate=Decimal('0.0010'))\nprint('Avg Exec:', res.average_execution_price, 'Gross:', res.gross_notional, 'Slippage bps:', res.slippage_bps, 'Fees:', res.fees, 'Total:', res.total_cost)"),
    ],
    "04_transaction_cost_analysis.ipynb": [
        ("md", "# 04 — Transaction Cost Analysis (TCA)\n\nUses backward-only `pd.merge_asof` arrival-price benchmarks and automated diagnostics."),
        ("code", "import sys; sys.path.insert(0, '..')\nfrom src.ingestion import generate_demo_tca_datasets\nfrom src.tca import analyze_tca\norders, execs, quotes = generate_demo_tca_datasets()\nres = analyze_tca(orders, execs, quotes)\nres['summary']"),
        ("code", "res['by_exchange']"),
    ],
    "05_portfolio_risk.ipynb": [
        ("md", "# 05 — Simulated Portfolio & Quantitative Risk\n\nComputes weighted-average cost P&L, 24/7 crypto VaR/CVaR/Sharpe/Sortino, and stress tests."),
        ("code", "import sys; sys.path.insert(0, '..')\nfrom src.ingestion import generate_demo_portfolio, generate_demo_candles\nfrom src.portfolio import PortfolioLedger\nfrom src.risk import calculate_risk_metrics, run_stress_tests\nledger = PortfolioLedger(generate_demo_portfolio())\np_sum = ledger.summarize()\ndf = generate_demo_candles('BTC/USD', num_bars=400)\nrm = calculate_risk_metrics(df['close'].pct_change().dropna(), interval='1h')\n{k: rm[k] for k in ['annualized_volatility', 'historical_var', 'expected_shortfall_cvar', 'sharpe_ratio', 'max_drawdown']}"),
        ("code", "run_stress_tests(p_sum['positions_df'])"),
    ],
    "06_strategy_backtesting.ipynb": [
        ("md", "# 06 — Historical Strategy Backtesting\n\nCompares baseline strategies net of fees & slippage with strict zero look-ahead execution."),
        ("code", "import sys; sys.path.insert(0, '..')\nimport pandas as pd\nfrom src.ingestion import generate_demo_candles\nfrom src.backtesting import run_backtest, run_cost_sensitivity_matrix\ndf = generate_demo_candles('BTC/USD', num_bars=500)\nrows = [run_backtest(df, s, interval='1h')['metrics'] for s in ('ma_crossover', 'mean_reversion', 'momentum', 'buy_and_hold')]\npd.DataFrame(rows)[['strategy', 'gross_return', 'net_return', 'sharpe_ratio', 'max_drawdown', 'num_trades', 'total_fees']]"),
        ("code", "run_cost_sensitivity_matrix(df, 'ma_crossover', interval='1h')"),
    ],
    "07_market_anomaly_detection.ipynb": [
        ("md", "# 07 — Market Anomaly Detection\n\nValidates detection and classification across all 7 deterministic scenarios."),
        ("code", "import sys; sys.path.insert(0, '..')\nfrom src.ingestion import generate_demo_anomaly_scenarios\nfrom src.anomalies import detect_anomalies, events_to_df\nscenarios = generate_demo_anomaly_scenarios()\nfor name, sdf in scenarios.items():\n    evs = detect_anomalies(sdf)\n    print(f'{name}: {len(evs)} event(s) -> {[(e.anomaly_type, e.classification.value) for e in evs]}')"),
    ],
}


def main() -> None:
    for fname, cells in NOTEBOOKS.items():
        path = NB_DIR / fname
        nb = _nb(cells)
        client = NotebookClient(nb, timeout=60, kernel_name="python3", resources={"metadata": {"path": str(NB_DIR)}})
        client.execute()
        nbformat.write(nb, path)
        print(f"Executed & saved: {path}")


if __name__ == "__main__":
    main()
