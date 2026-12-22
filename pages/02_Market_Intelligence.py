"""Page 2: Live Market Intelligence."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from src.analytics import compute_candle_features, compute_cross_exchange_deviations
from src.utils.ui import apply_terminal_layout, get_services, plotly_dark_layout

st.set_page_config(page_title="Market Intelligence | CryptoQuant", page_icon="📈", layout="wide")
ctx = apply_terminal_layout(
    "Live Market Intelligence",
    "Real-time/demo quotes, OHLCV candlesticks, rolling volatility, cross-venue deviations & trade tape",
)
market_svc, _ = get_services()

quotes, errors = market_svc.fetch_quotes(ctx["symbol"], ctx["exchanges"], mode=ctx["mode"])
if errors:
    st.warning(f"Exchange errors: {errors}")

dev_df = compute_cross_exchange_deviations(quotes)
if not dev_df.empty:
    st.markdown('<div class="cq-section">Cross-Exchange Quote Matrix</div>', unsafe_allow_html=True)
    st.dataframe(dev_df, use_container_width=True, hide_index=True)

primary_ex = st.selectbox("Primary Venue for Chart & Trade Tape", ctx["exchanges"])
candles, source, c_err = market_svc.fetch_candles(ctx["symbol"], primary_ex, ctx["interval"], 240, ctx["mode"])
if c_err:
    st.error(f"Candle fetch error: {c_err}")
elif not candles.empty:
    feat = compute_candle_features(candles, interval=ctx["interval"])
    st.caption(f"Candle Data Source: **{source.value.upper()}** | Bars: {len(feat)}")

    fig = go.Figure(
        data=[
            go.Candlestick(
                x=feat["timestamp"], open=feat["open"], high=feat["high"], low=feat["low"], close=feat["close"],
                name=ctx["symbol"], increasing_line_color="#10b981", decreasing_line_color="#ef4444",
            ),
            go.Scatter(x=feat["timestamp"], y=feat["vwap"], name="Cumulative VWAP", line=dict(color="#22d3ee", width=1.5)),
        ]
    )
    fig.update_layout(xaxis_rangeslider_visible=False)
    plotly_dark_layout(fig, f"{ctx['symbol']} — {primary_ex} ({ctx['interval']})", 410)
    st.plotly_chart(fig, use_container_width=True)

    c1, c2 = st.columns(2)
    with c1:
        vfig = px.bar(feat, x="timestamp", y="volume", color_discrete_sequence=["#3b82f6"])
        plotly_dark_layout(vfig, "Trading Volume (Base Asset)", 260)
        st.plotly_chart(vfig, use_container_width=True)
    with c2:
        rfig = px.line(feat.dropna(subset=["rolling_vol"]), x="timestamp", y="rolling_vol", color_discrete_sequence=["#f59e0b"])
        plotly_dark_layout(rfig, "Rolling Annualized Volatility (24/7)", 260)
        st.plotly_chart(rfig, use_container_width=True)

    if not dev_df.empty and len(dev_df) >= 2:
        dfig = px.bar(
            dev_df, x="exchange", y="deviation_vs_median_bps", color="deviation_vs_median_bps",
            color_continuous_scale=["#ef4444", "#64748b", "#10b981"],
        )
        plotly_dark_layout(dfig, "Cross-Exchange Mid-Price Deviation vs Median (bps)", 260)
        st.plotly_chart(dfig, use_container_width=True)

trades, t_err = market_svc.fetch_trades(ctx["symbol"], primary_ex, limit=40, mode=ctx["mode"])
st.markdown('<div class="cq-section">Recent Public Trades Tape</div>', unsafe_allow_html=True)
if t_err:
    st.warning(t_err)
elif trades:
    tdf = pd.DataFrame(
        [
            {
                "trade_id": t.trade_id,
                "timestamp": t.timestamp.strftime("%H:%M:%S UTC"),
                "side": t.side.upper(),
                "price": float(t.price),
                "quantity": float(t.quantity),
                "notional_usd": float(t.price * t.quantity),
                "source": t.data_source.value,
            }
            for t in trades
        ]
    )
    st.dataframe(tdf, use_container_width=True, hide_index=True)
