"""Unit tests for backtesting (zero look-ahead), market regimes, and 7 anomaly scenarios."""

from __future__ import annotations

import pandas as pd
import pytest
from src.anomalies import detect_anomalies, events_to_df
from src.backtesting import (
    STRATEGY_CATALOG,
    generate_target_position,
    run_backtest,
    run_cost_sensitivity_matrix,
    run_walk_forward_validation,
)
from src.ingestion import generate_demo_anomaly_scenarios, generate_demo_candles
from src.models import AnomalyClassification
from src.regimes import analyze_strategy_by_regime, classify_market_regimes


class TestBacktestingEngine:
    def test_no_lookahead_bias_signal_invariance(self):
        """Mutating future candles must NOT alter past signals or past equity."""
        df = generate_demo_candles("BTC/USD", num_bars=200)
        df_mut = df.copy()
        df_mut.loc[150:, ["open", "high", "low", "close"]] *= 5.0

        sig1 = generate_target_position(df, "ma_crossover", {"short_window": 10, "long_window": 25})
        sig2 = generate_target_position(df_mut, "ma_crossover", {"short_window": 10, "long_window": 25})
        pd.testing.assert_series_equal(sig1.iloc[:150], sig2.iloc[:150])

        bt1 = run_backtest(df, "ma_crossover", {"short_window": 10, "long_window": 25})
        bt2 = run_backtest(df_mut, "ma_crossover", {"short_window": 10, "long_window": 25})
        pd.testing.assert_series_equal(
            bt1["equity_df"]["equity"].iloc[:150],
            bt2["equity_df"]["equity"].iloc[:150],
        )

    def test_all_strategies_run_and_fees_reduce_net_return(self):
        df = generate_demo_candles("BTC/USD", num_bars=240)
        for strat in STRATEGY_CATALOG:
            res = run_backtest(df, strategy=strat, fee_rate=0.0020, slippage_bps=10.0)
            m = res["metrics"]
            assert m["final_value"] > 0
            assert m["net_return"] <= m["gross_return"] + 1e-6

    def test_stop_loss_and_walk_forward(self):
        df = generate_demo_candles("ETH/USD", num_bars=300)
        bt = run_backtest(df, "ma_crossover", stop_loss_pct=0.03, take_profit_pct=0.08)
        assert "num_trades" in bt["metrics"]

        mat = run_cost_sensitivity_matrix(df, "ma_crossover", fee_rates=[0.0, 0.005], slippage_bps_list=[0.0, 25.0])
        assert mat.shape == (2, 2)
        assert mat.iloc[0, 0] >= mat.iloc[1, 1] - 1e-6

        wf = run_walk_forward_validation(df, "ma_crossover")
        assert sum(wf["split_sizes"].values()) == len(df)
        assert "out_of_sample_metrics" in wf

    def test_backtest_input_validation(self):
        with pytest.raises(ValueError):
            run_backtest(pd.DataFrame(), "ma_crossover")
        with pytest.raises(ValueError):
            run_backtest(generate_demo_candles(num_bars=30), "ma_crossover", initial_capital=-100)


class TestMarketRegimes:
    def test_regime_classification_and_breakdown(self):
        df = generate_demo_candles("BTC/USD", num_bars=300)
        reg = classify_market_regimes(df, interval="1h")
        assert {"vol_regime", "trend_regime", "liquidity_proxy_regime"}.issubset(reg.columns)
        bt = run_backtest(df, "momentum", interval="1h")
        summary = analyze_strategy_by_regime(bt["equity_df"], reg, "vol_regime", "1h")
        assert not summary.empty
        assert set(summary["regime"]).issubset({"High Volatility", "Low Volatility"})


class TestAnomalyDetection:
    def test_all_seven_deterministic_scenarios(self):
        scenarios = generate_demo_anomaly_scenarios()
        assert len(scenarios) == 7

        ev1 = detect_anomalies(scenarios["genuine_market_decline"])
        assert any(e.classification == AnomalyClassification.GENUINE_MARKET_MOVE for e in ev1)

        ev2 = detect_anomalies(scenarios["isolated_exchange_spike"])
        assert any(e.classification == AnomalyClassification.EXCHANGE_SPECIFIC_EVENT for e in ev2)

        ev3 = detect_anomalies(scenarios["missing_records_gap"])
        assert any(e.anomaly_type == "missing_historical_gap" for e in ev3)

        ev4 = detect_anomalies(scenarios["stale_order_book"])
        assert any(e.anomaly_type == "stale_quote_feed" for e in ev4)

        ev5 = detect_anomalies(scenarios["sudden_spread_widening"])
        assert any(e.anomaly_type == "abnormal_spread_widening" for e in ev5)

        ev6 = detect_anomalies(scenarios["duplicate_trade_records"])
        assert any(e.anomaly_type == "duplicate_records" for e in ev6)

        ev7 = detect_anomalies(scenarios["invalid_negative_quantities"])
        assert any(e.anomaly_type == "negative_quantity" for e in ev7)

        adf = events_to_df(ev7)
        assert not adf.empty

    def test_isolation_forest_and_crossed_book(self):
        scenarios = generate_demo_anomaly_scenarios()
        ev = detect_anomalies(scenarios["isolated_exchange_spike"], use_isolation_forest=True)
        assert any(e.anomaly_type == "isolation_forest_outlier" for e in ev)

        bad_df = scenarios["missing_records_gap"].iloc[:20].copy()
        bad_df.loc[5, "bid"] = bad_df.loc[5, "ask"] + 100.0
        bad_df.loc[6, "price"] = -1.0
        ev_bad = detect_anomalies(bad_df)
        types = {e.anomaly_type for e in ev_bad}
        assert "crossed_order_book" in types
        assert "invalid_price" in types
