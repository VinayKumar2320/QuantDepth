"""Page 9: Strategy Backtesting & Cost Sensitivity."""

import uuid

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from src.backtesting import (
    STRATEGY_CATALOG,
    run_backtest,
    run_cost_sensitivity_matrix,
    run_walk_forward_validation,
)
from src.utils.ui import apply_terminal_layout, get_services, kpi_card, plotly_dark_layout

st.set_page_config(page_title="Strategy Backtesting | CryptoQuant", page_icon="🧪", layout="wide")
ctx = apply_terminal_layout(
    "Historical Strategy Backtesting",
    "Zero look-ahead simulation (signal at close t → fill at open t+1), fees, slippage & walk-forward validation",
)
market_svc, db = get_services()

exch = st.selectbox("Historical Data Venue", ctx["exchanges"])
candles, source, err = market_svc.fetch_candles(ctx["symbol"], exch, ctx["interval"], 600, ctx["mode"])
if err or candles.empty:
    st.error(err or "No historical candles available.")
    st.stop()

st.caption(f"Data Source: **{source.value.upper()}** | Bars: {len(candles)} | Past performance does not guarantee future returns.")

c1, c2, c3, c4 = st.columns(4)
strat = c1.selectbox("Strategy", list(STRATEGY_CATALOG.keys()), format_func=lambda k: STRATEGY_CATALOG[k]["label"])
init_cap = c2.number_input("Initial Capital ($)", min_value=1000.0, value=100_000.0, step=10_000.0)
fee_bps = c3.number_input("Fee per Side (bps)", min_value=0.0, max_value=100.0, value=float(ctx["taker_fee_bps"]), step=1.0)
slip_bps = c4.number_input("Slippage per Side (bps)", min_value=0.0, max_value=100.0, value=5.0, step=1.0)

params: dict = {}
pc1, pc2, pc3, pc4 = st.columns(4)
if strat == "ma_crossover":
    params["short_window"] = pc1.slider("Short MA", 3, 40, 12)
    params["long_window"] = pc2.slider("Long MA", 10, 100, 36)
elif strat == "mean_reversion":
    params["window"] = pc1.slider("Rolling Window", 8, 60, 24)
    params["entry_z"] = pc2.slider("Entry Z", 0.8, 3.0, 1.8, 0.1)
    params["exit_z"] = pc3.slider("Exit Z", -0.5, 1.0, 0.2, 0.1)
elif strat == "momentum":
    params["lookback"] = pc1.slider("Lookback Bars", 5, 72, 24)
    params["entry_thresh"] = pc2.slider("Entry Return %", 0.0, 10.0, 1.5, 0.5) / 100.0
elif strat == "rsi":
    params["window"] = pc1.slider("RSI Window", 5, 30, 14)
    params["oversold"] = pc2.slider("Oversold", 15.0, 45.0, 30.0)
    params["overbought"] = pc3.slider("Overbought", 55.0, 85.0, 70.0)
sl_pct = pc4.number_input("Stop-Loss % (0 = off)", 0.0, 50.0, 0.0, 1.0) / 100.0 or None

res = run_backtest(
    candles, strategy=strat, parameters=params, interval=ctx["interval"],
    initial_capital=init_cap, fee_rate=fee_bps / 10000.0, slippage_bps=slip_bps, stop_loss_pct=sl_pct,
)
m = res["metrics"]
db.save_backtest_run(f"BT-{uuid.uuid4().hex[:8].upper()}", strat, exch, ctx["symbol"], ctx["interval"], m, params, source.value)

k1, k2, k3, k4, k5 = st.columns(5)
k1.markdown(kpi_card("Net Return", f"{m['net_return'] * 100:.2f}%", f"Gross: {m['gross_return'] * 100:.2f}%", "pos" if m["net_return"] > 0 else "neg"), unsafe_allow_html=True)
k2.markdown(kpi_card("Buy & Hold", f"{m['benchmark_return'] * 100:.2f}%", f"Excess: {m['excess_return_vs_bh'] * 100:+.2f}%"), unsafe_allow_html=True)
k3.markdown(kpi_card("Sharpe Ratio", f"{m['sharpe_ratio']:.2f}" if m["sharpe_ratio"] is not None else "N/A", f"Max DD: {(m['max_drawdown'] or 0) * 100:.2f}%", "accent"), unsafe_allow_html=True)
k4.markdown(kpi_card("Trades / Win Rate", f"{m['num_trades']} / {m['win_rate'] * 100:.1f}%", f"PF: {m['profit_factor']:.2f}" if m["profit_factor"] else "PF: N/A"), unsafe_allow_html=True)
k5.markdown(kpi_card("Cost Drag", f"{m['cost_drag_pct']:.2f}%", f"Fees: ${m['total_fees']:,.0f} | Slip: ${m['total_slippage_usd']:,.0f}", "neg"), unsafe_allow_html=True)

eq = res["equity_df"]
fig = go.Figure()
fig.add_trace(go.Scatter(x=eq["timestamp"], y=eq["equity"], name="Strategy (Net)", line=dict(color="#22d3ee", width=2.2)))
fig.add_trace(go.Scatter(x=eq["timestamp"], y=eq["gross_equity"], name="Strategy (Gross)", line=dict(color="#10b981", width=1.4, dash="dot")))
fig.add_trace(go.Scatter(x=eq["timestamp"], y=eq["buy_hold_equity"], name="Buy & Hold", line=dict(color="#94a3b8", dash="dash")))
plotly_dark_layout(fig, f"{STRATEGY_CATALOG[strat]['label']} — Gross vs Net Equity Curve", 370)
st.plotly_chart(fig, use_container_width=True)

tab1, tab2, tab3 = st.tabs(["💰 Cost Sensitivity Matrix", "🔁 Walk-Forward Validation", "📒 Trade Ledger"])
with tab1:
    mat = run_cost_sensitivity_matrix(candles, strategy=strat, parameters=params, interval=ctx["interval"], initial_capital=init_cap)
    hm = px.imshow(mat, text_auto=".1f", color_continuous_scale="RdYlGn", aspect="auto")
    plotly_dark_layout(hm, "Net Return (%) — Trading Fees vs Slippage (bps)", 330)
    st.plotly_chart(hm, use_container_width=True)
with tab2:
    if strat in ("ma_crossover", "mean_reversion"):
        wf = run_walk_forward_validation(candles, strategy=strat, interval=ctx["interval"], fee_rate=fee_bps / 10000.0, slippage_bps=slip_bps)
        st.info(f"Split sizes: Train={wf['split_sizes']['train']} | Val={wf['split_sizes']['validation']} | Out-of-Sample Test={wf['split_sizes']['test']} | Selected Params: `{wf['best_params']}`")
        wc1, wc2 = st.columns(2)
        wc1.metric("In-Sample Net Return", f"{wf['in_sample_metrics']['net_return'] * 100:.2f}%")
        wc2.metric("Out-of-Sample Net Return", f"{wf['out_of_sample_metrics']['net_return'] * 100:.2f}%")
        st.dataframe(wf["grid_results_df"], use_container_width=True, hide_index=True)
    else:
        st.info("Walk-forward grid search is enabled for MA Crossover and Mean Reversion strategies.")
with tab3:
    if not res["trades_df"].empty:
        st.dataframe(res["trades_df"], use_container_width=True, hide_index=True)
    else:
        st.caption("No closed trades generated during this window.")
