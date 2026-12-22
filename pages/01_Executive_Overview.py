"""Page 1: Executive Overview."""

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from src.analytics import compute_cross_exchange_deviations
from src.anomalies import detect_anomalies, events_to_df
from src.backtesting import run_backtest
from src.execution import compare_exchange_execution
from src.ingestion import generate_demo_anomaly_scenarios
from src.liquidity import compare_liquidity
from src.utils.ui import apply_terminal_layout, get_services, kpi_card, plotly_dark_layout

st.set_page_config(page_title="Executive Overview | CryptoQuant", page_icon="📊", layout="wide")
ctx = apply_terminal_layout(
    "Executive Overview",
    "Cross-exchange liquidity, execution cost snapshot, simulated portfolio, backtest & anomaly summary",
)
market_svc, _ = get_services()

quotes, errors = market_svc.fetch_quotes(ctx["symbol"], ctx["exchanges"], mode=ctx["mode"])
btc_quotes, _ = market_svc.fetch_quotes("BTC/USD", ctx["exchanges"], mode=ctx["mode"])
eth_quotes, _ = market_svc.fetch_quotes("ETH/USD", ctx["exchanges"], mode=ctx["mode"])
books, _ = market_svc.fetch_order_books(ctx["symbol"], ctx["exchanges"], limit=40, mode=ctx["mode"])
candles, c_src, _ = market_svc.fetch_candles(ctx["symbol"], ctx["exchanges"][0], ctx["interval"], 300, ctx["mode"])

if errors:
    st.warning(f"Unavailable venues: {errors}")

btc_px = sum(float(q.mid_price) for q in btc_quotes.values()) / len(btc_quotes) if btc_quotes else None
eth_px = sum(float(q.mid_price) for q in eth_quotes.values()) / len(eth_quotes) if eth_quotes else None
liq_df = compare_liquidity(books)
exec_df = compare_exchange_execution(books, "buy", 5.0 if "BTC" in ctx["symbol"] else 25.0)
best_venue = exec_df.iloc[0]["exchange"] if not exec_df.empty else "N/A"
best_cost_bps = exec_df.iloc[0]["all_in_cost_bps"] if not exec_df.empty else 0.0

p_sum = st.session_state["portfolio_ledger"].summarize()
bt_res = run_backtest(candles, "ma_crossover", interval=ctx["interval"], fee_rate=ctx["taker_fee_rate"]) if not candles.empty else None
anoms = detect_anomalies(generate_demo_anomaly_scenarios()["isolated_exchange_spike"])

# Top KPI row
cols = st.columns(5)
cols[0].markdown(kpi_card("Connected Venues", f"{len(quotes)}/{len(ctx['exchanges'])}", ctx["mode"].upper(), "accent"), unsafe_allow_html=True)
cols[1].markdown(kpi_card("BTC/USD Mid", f"${btc_px:,.2f}" if btc_px else "N/A", "Cross-venue avg"), unsafe_allow_html=True)
cols[2].markdown(kpi_card("ETH/USD Mid", f"${eth_px:,.2f}" if eth_px else "N/A", "Cross-venue avg"), unsafe_allow_html=True)
cols[3].markdown(kpi_card("Lowest Cost Venue", best_venue, f"{best_cost_bps:.2f} bps all-in", "pos"), unsafe_allow_html=True)
pnl_tone = "pos" if p_sum["total_pnl_usd"] >= 0 else "neg"
cols[4].markdown(kpi_card("Sim. Portfolio P&L", f"${p_sum['total_pnl_usd']:,.2f}", f"Gross: ${p_sum['gross_exposure_usd']:,.0f}", pnl_tone), unsafe_allow_html=True)

# Charts row 1
c1, c2 = st.columns(2)
with c1:
    dev_df = compute_cross_exchange_deviations(quotes)
    if not dev_df.empty:
        fig = px.bar(
            dev_df, x="exchange", y="spread_bps", color="exchange",
            text_auto=".2f", color_discrete_sequence=["#22d3ee", "#10b981", "#f59e0b", "#6366f1"],
        )
        plotly_dark_layout(fig, f"{ctx['symbol']} Bid-Ask Spread by Exchange (bps)", 320)
        st.plotly_chart(fig, use_container_width=True)
with c2:
    if not liq_df.empty:
        fig2 = px.bar(
            liq_df, x="exchange", y=["depth_5bps_usd", "depth_10bps_usd", "depth_25bps_usd"],
            barmode="group",
            color_discrete_sequence=["#10b981", "#22d3ee", "#6366f1"],
        )
        plotly_dark_layout(fig2, f"{ctx['symbol']} Order Book Depth Across Windows (USD)", 320)
        st.plotly_chart(fig2, use_container_width=True)

# Charts row 2
c3, c4 = st.columns(2)
with c3:
    if not p_sum["by_asset"].empty:
        fig3 = px.pie(
            p_sum["by_asset"].assign(abs_exp=lambda d: d["exposure_usd"].abs()),
            names="asset", values="abs_exp", hole=0.52,
            color_discrete_sequence=["#22d3ee", "#10b981", "#818cf8", "#f59e0b", "#f43f5e"],
        )
        plotly_dark_layout(fig3, "Simulated Portfolio Gross Exposure by Asset", 300)
        st.plotly_chart(fig3, use_container_width=True)
with c4:
    if bt_res:
        eq = bt_res["equity_df"]
        fig4 = go.Figure()
        fig4.add_trace(go.Scatter(x=eq["timestamp"], y=eq["equity"], name="MA Crossover (Net)", line=dict(color="#22d3ee", width=2)))
        fig4.add_trace(go.Scatter(x=eq["timestamp"], y=eq["buy_hold_equity"], name="Buy & Hold", line=dict(color="#94a3b8", dash="dot")))
        plotly_dark_layout(fig4, f"Baseline Backtest ({ctx['symbol']}, {c_src.value.upper()} data)", 300)
        st.plotly_chart(fig4, use_container_width=True)

st.markdown('<div class="cq-section">Execution Cost Summary & Recent Anomaly Alerts</div>', unsafe_allow_html=True)
t1, t2 = st.columns([3, 2])
with t1:
    if not exec_df.empty:
        st.dataframe(
            exec_df[["rank", "exchange", "filled_qty", "fill_pct", "avg_exec_price", "fees_usd", "total_cost_usd", "all_in_cost_bps"]],
            use_container_width=True, hide_index=True,
        )
with t2:
    anom_df = events_to_df(anoms)
    if not anom_df.empty:
        st.caption("Sample Synthetic Anomaly Check (Isolated Spike Scenario):")
        st.dataframe(anom_df[["anomaly_type", "exchange", "severity", "classification"]], use_container_width=True, hide_index=True)
