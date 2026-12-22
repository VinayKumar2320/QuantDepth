"""Unit tests for core market microstructure, execution, comparison, routing, TCA, portfolio & risk."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest
from src.execution import (
    compare_exchange_execution,
    compute_size_impact_curve,
    simulate_order_execution,
)
from src.ingestion import (
    generate_demo_candles,
    generate_demo_order_book,
    generate_demo_portfolio,
    generate_demo_tca_datasets,
)
from src.liquidity import (
    analyze_order_book,
    build_depth_curve_df,
    calculate_imbalance,
    calculate_mid_price,
    calculate_spread,
    calculate_spread_bps,
    compare_liquidity,
)
from src.models import (
    DataQualityStatus,
    DataSource,
    OrderBook,
    OrderBookLevel,
    OrderSide,
    OrderType,
    SimulatedOrder,
)
from src.portfolio import PortfolioLedger, import_trades_csv
from src.risk import (
    calculate_risk_metrics,
    compute_correlation_matrix,
    compute_max_drawdown,
    run_stress_tests,
)
from src.routing import simulate_smart_order_routing
from src.tca import analyze_tca
from src.utils import resolve_safe_path, sanitize_excel_cell, to_decimal


def _make_book(exchange: str, symbol: str, bids: list[tuple[str, str]], asks: list[tuple[str, str]]) -> OrderBook:
    return OrderBook(
        exchange=exchange,
        symbol=symbol,
        bids=[OrderBookLevel(price=Decimal(p), quantity=Decimal(q), side="bid") for p, q in bids],
        asks=[OrderBookLevel(price=Decimal(p), quantity=Decimal(q), side="ask") for p, q in asks],
        data_source=DataSource.SYNTHETIC,
    )


class TestLiquidityMicrostructure:
    def test_spread_mid_imbalance(self):
        bid, ask = Decimal("99990"), Decimal("100010")
        assert calculate_spread(bid, ask) == Decimal("20")
        assert calculate_mid_price(bid, ask) == Decimal("100000")
        assert calculate_spread_bps(bid, ask) == Decimal("2")
        assert calculate_imbalance(Decimal("30"), Decimal("10")) == Decimal("0.5")
        assert calculate_imbalance(Decimal("0"), Decimal("0")) == Decimal("0")

    def test_analyze_order_book_windows(self):
        ob = _make_book(
            "demo_alpha",
            "BTC/USD",
            bids=[("99990", "1"), ("99950", "2"), ("99000", "5")],
            asks=[("100010", "1"), ("100050", "3"), ("101000", "4")],
        )
        m = analyze_order_book(ob)
        assert m["spread"] == 20.0
        assert m["mid_price"] == 100000.0
        assert m["spread_bps"] == 2.0
        assert m["depth_5bps_usd"] > 0
        assert m["depth_100bps_usd"] >= m["depth_10bps_usd"]
        curve = build_depth_curve_df(ob)
        assert len(curve) == 6
        assert "cum_notional" in curve.columns

    def test_empty_and_crossed_order_books(self):
        empty = OrderBook(exchange="x", symbol="BTC/USD", bids=[], asks=[])
        assert empty.data_quality_status == DataQualityStatus.MISSING
        assert analyze_order_book(empty)["spread"] is None

        crossed = _make_book("x", "BTC/USD", bids=[("100050", "1")], asks=[("100000", "1")])
        assert crossed.data_quality_status == DataQualityStatus.CROSSED

    def test_compare_liquidity(self):
        books = {
            "a": generate_demo_order_book("demo_alpha", "BTC/USD", 20),
            "b": generate_demo_order_book("demo_beta", "BTC/USD", 20),
        }
        df = compare_liquidity(books)
        assert len(df) == 2
        assert df["spread_bps"].iloc[0] <= df["spread_bps"].iloc[1]


class TestExecutionSimulator:
    def test_prompt_deterministic_buy_example(self):
        """Verify exact deterministic example from Section 13 of requirements."""
        ob = _make_book(
            "test_venue",
            "BTC/USD",
            bids=[("99990", "10")],
            asks=[("100000", "1"), ("100100", "2"), ("100300", "3")],
        )
        res = simulate_order_execution(
            order_book=ob,
            side=OrderSide.BUY,
            requested_quantity=Decimal("5"),
            order_type=OrderType.MARKET,
            fee_rate=Decimal("0.0010"),
            benchmark_price=Decimal("100000"),
        )
        assert res.executed_quantity == Decimal("5")
        assert res.unfilled_quantity == Decimal("0")
        assert res.fill_rate == Decimal("1")
        assert res.is_partial_fill is False
        assert res.average_execution_price == Decimal("100160")
        assert res.gross_notional == Decimal("500800")
        assert res.slippage_bps == Decimal("16")
        assert res.slippage_dollars == Decimal("800")
        assert res.fees == Decimal("500.80")
        assert res.total_cost == Decimal("501300.80")
        assert len(res.fills) == 3

    def test_market_sell_and_slippage(self):
        ob = _make_book(
            "test_venue",
            "BTC/USD",
            bids=[("100000", "2"), ("99800", "3")],
            asks=[("100020", "5")],
        )
        res = simulate_order_execution(ob, "sell", requested_quantity=4, fee_rate=Decimal("0.0010"))
        assert res.executed_quantity == Decimal("4")
        assert res.average_execution_price == Decimal("99900")
        assert res.gross_notional == Decimal("399600")
        assert res.slippage_bps == Decimal("10")
        assert res.net_proceeds == Decimal("399200.40")

    def test_partial_fill_and_limit_order(self):
        ob = _make_book(
            "test_venue",
            "BTC/USD",
            bids=[("99990", "1")],
            asks=[("100000", "1"), ("100500", "2")],
        )
        # Market partial fill
        res_m = simulate_order_execution(ob, "buy", requested_quantity=10, fee_rate=Decimal("0.0010"))
        assert res_m.is_partial_fill is True
        assert res_m.executed_quantity == Decimal("3")
        assert res_m.unfilled_quantity == Decimal("7")

        # Limit buy stops at 100100 — passive remainder NOT assumed filled
        res_l = simulate_order_execution(
            ob, "buy", requested_quantity=3, order_type="limit", limit_price=Decimal("100100")
        )
        assert res_l.executed_quantity == Decimal("1")
        assert res_l.unfilled_quantity == Decimal("2")
        assert res_l.is_partial_fill is True

    def test_invalid_inputs_and_empty_book(self):
        ob = _make_book("v", "BTC/USD", bids=[], asks=[])
        res = simulate_order_execution(ob, "buy", requested_quantity=2)
        assert res.executed_quantity == Decimal("0")
        assert res.is_partial_fill is True

        with pytest.raises(ValueError):
            simulate_order_execution(ob, "buy", requested_quantity=0)
        with pytest.raises(ValueError):
            simulate_order_execution(ob, "buy", requested_quantity=-1)
        with pytest.raises(ValueError):
            simulate_order_execution(ob, "buy", requested_quantity=1, order_type="limit")

    def test_exchange_comparison_prompt_example(self):
        """Verify exact Exchange A vs Exchange B comparison from Section 14 ($700.80 cheaper)."""
        ob_a = _make_book("exchange_a", "BTC/USD", bids=[("100190", "10")], asks=[("100200", "10")])
        ob_b = _make_book("exchange_b", "BTC/USD", bids=[("100070", "10")], asks=[("100080", "10")])
        df = compare_exchange_execution(
            {"exchange_a": ob_a, "exchange_b": ob_b},
            side="buy",
            requested_quantity=10,
            fee_overrides={"exchange_a": Decimal("0.0010"), "exchange_b": Decimal("0.0015")},
        )
        assert df.iloc[0]["exchange"] == "exchange_b"
        assert pytest.approx(df.iloc[0]["total_cost_usd"], rel=1e-9) == 1002301.20
        assert pytest.approx(df.iloc[1]["total_cost_usd"], rel=1e-9) == 1003002.00
        assert "700.80" in df.iloc[1]["ranking_reason"]

    def test_partial_fill_ranked_below_full_fill(self):
        ob_cheap_partial = _make_book("partial_v", "BTC/USD", bids=[("99000", "1")], asks=[("99010", "2")])
        ob_full = _make_book("full_v", "BTC/USD", bids=[("99900", "10")], asks=[("100000", "10")])
        df = compare_exchange_execution({"partial_v": ob_cheap_partial, "full_v": ob_full}, "buy", 5)
        assert df.iloc[0]["exchange"] == "full_v"
        assert df.iloc[1]["exchange"] == "partial_v"

    def test_size_impact_curve_and_by_notional(self):
        ob = generate_demo_order_book("demo_alpha", "BTC/USD", 20)
        res = simulate_order_execution(ob, "buy", requested_notional=150_000)
        assert res.executed_quantity > 0
        curve = compute_size_impact_curve(ob, "buy", [0.5, 2.0, 5.0])
        assert len(curve) == 3

    def test_simulated_order_model_validation(self):
        order = SimulatedOrder(order_id="O1", asset="BTC", exchange="demo_alpha", side="buy", requested_quantity=Decimal("1"))
        assert order.order_type == OrderType.MARKET
        with pytest.raises(ValueError):
            SimulatedOrder(order_id="O2", asset="BTC", exchange="demo_alpha", side="buy")


class TestSmartOrderRouting:
    def test_sor_excludes_crossed_and_currency_mismatch(self):
        books = {
            "demo_alpha": generate_demo_order_book("demo_alpha", "BTC/USD", 25),
            "demo_beta": generate_demo_order_book("demo_beta", "BTC/USD", 25),
            "crossed_v": _make_book("crossed_v", "BTC/USD", [("100500", "5")], [("100000", "5")]),
            "usdt_v": generate_demo_order_book("usdt_v", "BTC/USDT", 25),
        }
        res = simulate_smart_order_routing(
            books, side="buy", requested_quantity=8.0, target_quote_currency="USD"
        )
        assert "crossed_v" in res["excluded_exchanges"]
        assert "usdt_v" in res["excluded_exchanges"]
        assert res["sor"]["filled_qty"] == 8.0
        assert res["sor"]["total_cost_or_proceeds"] <= res["best_single_venue"]["total_cost_or_proceeds"] + 1e-6


class TestTCAEngine:
    def test_tca_synthetic_and_backward_only_join(self):
        orders, execs, quotes = generate_demo_tca_datasets(num_orders=20, seed=42)
        res = analyze_tca(orders, execs, quotes)
        assert res["summary"]["total_orders"] == 20
        assert len(res["by_exchange"]) >= 2
        assert len(res["diagnostics"]) > 0

        # Ensure merge_asof does NOT pull future quotes
        t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
        q_future = pd.DataFrame([
            {"timestamp": (t0 + timedelta(seconds=10)).isoformat(), "exchange": "v", "asset": "BTC/USD", "bid": 99999, "ask": 100001, "mid_price": 100000}
        ])
        o = pd.DataFrame([
            {"order_id": "X1", "exchange": "v", "asset": "BTC/USD", "side": "buy", "requested_quantity": 1.0, "submission_timestamp": t0.isoformat()}
        ])
        e = pd.DataFrame([
            {"execution_id": "E1", "order_id": "X1", "fill_timestamp": t0.isoformat(), "fill_price": 95000.0, "fill_quantity": 1.0, "fee_amount": 10.0}
        ])
        out = analyze_tca(o, e, q_future)
        assert pd.isna(out["orders"].iloc[0]["arrival_quote_ts"])


class TestPortfolioAndRisk:
    def test_weighted_average_cost_lifecycle(self):
        ledger = PortfolioLedger()
        ledger.apply_trade("BTC", "demo_alpha", "buy", 1, 90000, fee=90)
        ledger.apply_trade("BTC", "demo_alpha", "buy", 1, 100000, fee=100)
        s1 = ledger.summarize({"BTC": 105000})
        assert s1["positions_df"].iloc[0]["entry_price"] == 95000.0
        assert s1["unrealized_pnl_usd"] == 20000.0

        r = ledger.apply_trade("BTC", "demo_alpha", "sell", 1, 105000, fee=105)
        assert r["realized_pnl"] == 10000.0
        assert r["action"] == "reduced"

        r_close = ledger.apply_trade("BTC", "demo_alpha", "sell", 1, 100000, fee=100)
        assert r_close["action"] == "closed"
        assert len(ledger.positions) == 0

    def test_csv_import_and_missing_mark(self):
        df = pd.DataFrame([{"asset": "ETH", "exchange": "a", "side": "buy", "quantity": 10, "price": 3000, "fee": 30}])
        ledger = import_trades_csv(df)
        s = ledger.summarize({})
        assert s["gross_exposure_usd"] == 30000.0
        ledger.mark_to_market({})  # missing mark price handled safely
        assert ledger.positions[0].mark_price is None

    def test_risk_metrics_and_edge_cases(self):
        rng = np.random.default_rng(1)
        rets = pd.Series(rng.normal(0.001, 0.02, 200))
        m = calculate_risk_metrics(rets, interval="1d", confidence_level=0.95)
        assert m["status"] == "ok"
        assert m["historical_var"] > 0
        assert m["expected_shortfall_cvar"] >= m["historical_var"]
        assert m["max_drawdown"] <= 0

        # Zero volatility -> Sharpe/Sortino None (not fabricated)
        zero_vol = pd.Series([0.0] * 30)
        mz = calculate_risk_metrics(zero_vol, interval="1d")
        assert mz["sharpe_ratio"] is None

        # Insufficient observations
        assert calculate_risk_metrics(pd.Series([0.01, -0.01]))["status"] == "insufficient_data"

        mdd, dd = compute_max_drawdown(pd.Series([100, 120, 90, 110]), is_returns=False)
        assert pytest.approx(mdd, rel=1e-9) == -0.25

    def test_stress_tests_and_correlations(self):
        ledger = PortfolioLedger(generate_demo_portfolio())
        s = ledger.summarize()
        st_df = run_stress_tests(s["positions_df"])
        assert len(st_df) >= 7
        c_df = compute_correlation_matrix({
            "BTC": generate_demo_candles("BTC/USD", num_bars=120),
            "ETH": generate_demo_candles("ETH/USD", num_bars=120),
        })
        assert c_df.shape == (2, 2)


class TestSecurityHelpers:
    def test_formula_injection_and_path_traversal(self, tmp_path):
        assert sanitize_excel_cell("=CMD|' /C calc'!A0").startswith("'")
        assert sanitize_excel_cell("+1+1").startswith("'")
        assert sanitize_excel_cell("normal_text") == "normal_text"
        assert to_decimal("12.34") == Decimal("12.34")
        p = resolve_safe_path(tmp_path, "../../etc/passwd")
        assert p.parent == tmp_path.resolve()
