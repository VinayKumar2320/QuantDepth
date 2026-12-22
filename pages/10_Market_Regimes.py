"""Page 10: Market Regime Analysis."""

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from src.backtesting import STRATEGY_CATALOG, run_backtest
from src.regimes import analyze_strategy_by_regime, classify_market_regimes
from src.utils.ui import apply_terminal_layout, get_services, plotly_dark_layout

st.set_page_config(page_title="Market Regimes | CryptoQuant", page_icon="🌊", layout="wide")
ctx = apply_terminal_layout(
    "Market Regime Analysis",
    "Rolling look-ahead-free volatility, trend & volume-proxy liquidity regimes vs strategy performance",
)
market_svc, _ = get_services()

exch = st.selectbox("Venue", ctx["exchanges"])
strat = st.selectbox("Evaluate Strategy", list(STRATEGY_CATALOG.keys()), format_func=lambda k: STRATEGY_CATALOG[k]["label"])
candles, src, err = market_svc.fetch_candles(ctx["symbol"], exch, ctx["interval"], 600, ctx["mode"])
if err or candles.empty:
    st.error(err or "Candles unavailable.")
    st.stop()

st.info("Historical L2 order book snapshots are not available across full history; volume-based regimes are explicitly labeled as **liquidity proxies**.")
reg_df = classify_market_regimes(candles, interval=ctx["interval"])
bt = run_backtest(candles, strategy=strat, interval=ctx["interval"], fee_rate=ctx["taker_fee_rate"])

fig = go.Figure()
fig.add_trace(go.Scatter(x=reg_df["timestamp"], y=reg_df["close"], name="Close Price", line=dict(color="#e2e8f0", width=1.5)))
hi = reg_df[reg_df["vol_regime"] == "High Volatility"]
fig.add_trace(go.Scatter(x=hi["timestamp"], y=hi["close"], mode="markers", name="High Volatility Bars", marker=dict(color="#ef4444", size=3.5, opacity=0.6)))
plotly_dark_layout(fig, f"{ctx['symbol']} Price with Rolling High-Volatility Regime Markers ({src.value.upper()})", 340)
st.plotly_chart(fig, use_container_width=True)

for label, col in [
    ("Performance by Volatility Regime", "vol_regime"),
    ("Performance by Trend Regime", "trend_regime"),
    ("Performance by Liquidity Proxy Regime (Volume)", "liquidity_proxy_regime"),
]:
    st.markdown(f'<div class="cq-section">{label}</div>', unsafe_allow_html=True)
    bdf = analyze_strategy_by_regime(bt["equity_df"], reg_df, regime_col=col, interval=ctx["interval"])
    c1, c2 = st.columns([3, 2])
    c1.dataframe(bdf, use_container_width=True, hide_index=True)
    if not bdf.empty:
        fg = px.bar(bdf, x="regime", y="net_return_pct", color="regime", color_discrete_sequence=["#22d3ee", "#f59e0b"])
        plotly_dark_layout(fg, "Net Return (%)", 220)
        c2.plotly_chart(fg, use_container_width=True)
