"""Reproducible performance benchmarking suite for CryptoQuant."""

from __future__ import annotations

import json
import platform
import statistics
import sys
import tempfile
import time
import tracemalloc
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

from src.backtesting import run_backtest
from src.execution import compare_exchange_execution, simulate_order_execution
from src.ingestion import (
    generate_demo_candles,
    generate_demo_order_book,
    generate_demo_portfolio,
    generate_demo_tca_datasets,
)
from src.liquidity import compare_liquidity
from src.models import DataSource, OrderBook, OrderBookLevel
from src.portfolio import PortfolioLedger
from src.reporting import generate_excel_report, generate_pdf_report
from src.routing import simulate_smart_order_routing
from src.tca import analyze_tca


def _bench(name: str, fn, reps: int = 5) -> dict:
    times_ms = []
    tracemalloc.start()
    for _ in range(reps):
        t0 = time.perf_counter()
        fn()
        times_ms.append((time.perf_counter() - t0) * 1000.0)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {
        "benchmark": name,
        "repetitions": reps,
        "median_ms": round(statistics.median(times_ms), 2),
        "min_ms": round(min(times_ms), 2),
        "max_ms": round(max(times_ms), 2),
        "peak_memory_mb": round(peak / (1024 * 1024), 2),
    }


def _make_big_book(n_levels: int) -> OrderBook:
    bids = [
        OrderBookLevel(price=Decimal(str(round(96000.0 - i * 0.5, 2))), quantity=Decimal("0.25"), side="bid")
        for i in range(n_levels)
    ]
    asks = [
        OrderBookLevel(price=Decimal(str(round(96001.0 + i * 0.5, 2))), quantity=Decimal("0.25"), side="ask")
        for i in range(n_levels)
    ]
    return OrderBook(exchange="bench", symbol="BTC/USD", bids=bids, asks=asks, data_source=DataSource.SYNTHETIC)


def main() -> None:
    results = []

    # Vectorized market record processing
    for n in (10_000, 100_000, 1_000_000):
        rng = np.random.default_rng(42)
        prices = 96000.0 * np.exp(np.cumsum(rng.normal(0, 0.0005, n)))
        df = pd.DataFrame({"close": prices, "volume": rng.uniform(1.0, 10.0, n)})
        results.append(
            _bench(
                f"Returns + Rolling Vol ({n:,} records)",
                lambda d=df: (d["close"].pct_change().rolling(24).std(), (d["close"] * d["volume"]).cumsum()),
                reps=3 if n == 1_000_000 else 5,
            )
        )

    # Order book execution simulation
    for lvls in (100, 1_000, 10_000):
        ob = _make_big_book(lvls)
        qty = Decimal(str(lvls * 0.12))
        results.append(
            _bench(
                f"Market Buy Simulation ({lvls:,} L2 levels)",
                lambda b=ob, q=qty: simulate_order_execution(b, "buy", requested_quantity=q),
                reps=5,
            )
        )

    # Multi-exchange comparison & SOR
    books = {
        "demo_alpha": generate_demo_order_book("demo_alpha", "BTC/USD", 50),
        "demo_beta": generate_demo_order_book("demo_beta", "BTC/USD", 50),
        "demo_gamma": generate_demo_order_book("demo_gamma", "BTC/USD", 50),
    }
    results.append(
        _bench("Multi-Exchange Execution Comparison (3 venues)", lambda: compare_exchange_execution(books, "buy", 5.0), reps=7)
    )
    results.append(
        _bench("Smart Order Routing Simulation (3 venues)", lambda: simulate_smart_order_routing(books, "buy", 12.0), reps=7)
    )

    # Backtesting
    candles = generate_demo_candles("BTC/USD", num_bars=1000)
    results.append(
        _bench("Backtest MA Crossover (1,000 bars)", lambda: run_backtest(candles, "ma_crossover"), reps=5)
    )

    # Report generation
    liq_df = compare_liquidity(books)
    ex_comp = compare_exchange_execution(books, "buy", 5.0)
    o, e, q = generate_demo_tca_datasets(num_orders=36)
    tca = analyze_tca(o, e, q)
    p_sum = PortfolioLedger(generate_demo_portfolio()).summarize()

    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        results.append(
            _bench(
                "Excel 13-Sheet Workbook Generation",
                lambda: generate_excel_report(
                    tp / "b.xlsx", "offline", liq_df, ex_comp, pd.DataFrame(), liq_df,
                    pd.DataFrame(), pd.DataFrame(), tca["orders"], p_sum["positions_df"],
                    {"annualized_volatility": 0.6, "sharpe_ratio": 1.1, "max_drawdown": -0.15},
                    pd.DataFrame(), pd.DataFrame(), pd.DataFrame(),
                ),
                reps=3,
            )
        )
        results.append(
            _bench(
                "PDF Research Report Generation",
                lambda: generate_pdf_report(
                    tp / "b.pdf", "CryptoQuant Report", "offline", liq_df, ex_comp, p_sum,
                    {"annualized_volatility": 0.6, "sharpe_ratio": 1.1, "max_drawdown": -0.15},
                    pd.DataFrame(), tca["summary"], pd.DataFrame(),
                ),
                reps=3,
            )
        )

    payload = {
        "hardware": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python": sys.version.split()[0],
        "results": results,
    }
    out = Path(__file__).resolve().parent / "latest_results.json"
    out.write_text(json.dumps(payload, indent=2))
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
