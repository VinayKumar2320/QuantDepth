"""Page 3: Liquidity Intelligence Engine."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from src.liquidity import analyze_order_book, build_depth_curve_df, compare_liquidity
from src.utils.ui import apply_terminal_layout, get_services, kpi_card, plotly_dark_layout

st.set_page_config(page_title="Liquidity Intelligence | CryptoQuant", page_icon="💧", layout="wide")
ctx = apply_terminal_layout(
    "Liquidity Intelligence",
    "Level 2 order book depth, relative spreads, imbalance, concentration & price impact estimates",
)
market_svc, db = get_services()

books, errors = market_svc.fetch_order_books(ctx["symbol"], ctx["exchanges"], limit=40, mode=ctx["mode"])
if errors:
    st.warning(f"Exchange errors: {errors}")
if not books:
    st.error("No order books available for the selected configuration.")
    st.stop()

comp_df = compare_liquidity(books)
st.markdown('<div class="cq-section">Multi-Exchange Liquidity Snapshot</div>', unsafe_allow_html=True)
st.dataframe(comp_df, use_container_width=True, hide_index=True)

focus_ex = st.selectbox("Inspect L2 Order Book", list(books.keys()))
ob = books[focus_ex]
metrics = analyze_order_book(ob)

# Persist snapshot for historical tracking (explicitly tagged by data_source)
db.save_orderbook_snapshot(
    exchange=ob.exchange,
    symbol=ob.symbol,
    snapshot_ts=ob.snapshot_timestamp.isoformat(),
    metrics=metrics,
    bids=[(float(lvl.price), float(lvl.quantity)) for lvl in ob.bids],
    asks=[(float(lvl.price), float(lvl.quantity)) for lvl in ob.asks],
    quality_status=ob.data_quality_status.value,
    data_source=ob.data_source.value,
)

k1, k2, k3, k4 = st.columns(4)
k1.markdown(kpi_card("Spread (bps)", f"{metrics['spread_bps']:.2f} bps", f"Abs: ${metrics['spread']:,.4f}", "accent"), unsafe_allow_html=True)
k2.markdown(kpi_card("Depth ±10 bps", f"${metrics['depth_10bps_usd']:,.0f}", f"±25 bps: ${metrics['depth_25bps_usd']:,.0f}"), unsafe_allow_html=True)
imb = metrics["imbalance_10bps"]
k3.markdown(kpi_card("Imbalance (±10 bps)", f"{imb:+.3f}", "Bid-heavy" if imb > 0 else "Ask-heavy", "pos" if imb > 0 else "neg"), unsafe_allow_html=True)
k4.markdown(kpi_card("Concentration (10 bps)", f"{metrics['liquidity_concentration_10bps'] * 100:.1f}%", f"Quality: {metrics['quality_status'].upper()}"), unsafe_allow_html=True)

depth_df = build_depth_curve_df(ob)
if not depth_df.empty:
    bids_d = depth_df[depth_df["side"] == "bid"].sort_values("price")
    asks_d = depth_df[depth_df["side"] == "ask"].sort_values("price")

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=bids_d["price"], y=bids_d["cum_notional"], fill="tozeroy", name="Cumulative Bids (USD)", line=dict(color="#10b981", width=2)))
    fig.add_trace(go.Scatter(x=asks_d["price"], y=asks_d["cum_notional"], fill="tozeroy", name="Cumulative Asks (USD)", line=dict(color="#ef4444", width=2)))
    plotly_dark_layout(fig, f"{focus_ex} Cumulative Order Book Depth — {ctx['symbol']}", 360)
    st.plotly_chart(fig, use_container_width=True)

c1, c2 = st.columns(2)
with c1:
    win_rows = [
        {"window": f"±{w} bps", "Bid (USD)": d["bid_usd"], "Ask (USD)": d["ask_usd"]}
        for w, d in metrics["depth_windows"].items()
    ]
    wdf = pd.DataFrame(win_rows)
    if not wdf.empty:
        fig_w = px.bar(wdf, x="window", y=["Bid (USD)", "Ask (USD)"], barmode="group", color_discrete_sequence=["#10b981", "#ef4444"])
        plotly_dark_layout(fig_w, "Bid vs Ask Depth by Window", 300)
        st.plotly_chart(fig_w, use_container_width=True)
with c2:
    if not comp_df.empty:
        fig_i = px.bar(
            comp_df, x="exchange", y="imbalance_10bps", color="imbalance_10bps",
            color_continuous_scale=["#ef4444", "#64748b", "#10b981"],
        )
        plotly_dark_layout(fig_i, "Order Book Imbalance (±10 bps) by Exchange", 300)
        st.plotly_chart(fig_i, use_container_width=True)

st.markdown('<div class="cq-section">Estimated Buy Price Impact (bps) & Raw L2 Ladder</div>', unsafe_allow_html=True)
imp_df = pd.DataFrame(
    [{"Order Notional": k, "Impact vs Mid (bps)": v if v is not None else "Insufficient depth"} for k, v in metrics["price_impact_buy_bps"].items()]
)
st.dataframe(imp_df, use_container_width=True, hide_index=True)

lcol, rcol = st.columns(2)
with lcol:
    st.caption("Top Bids (Descending)")
    st.dataframe(
        pd.DataFrame([{"price": float(lvl.price), "qty": float(lvl.quantity), "notional_usd": float(lvl.notional_value)} for lvl in ob.bids[:15]]),
        use_container_width=True, hide_index=True,
    )
with rcol:
    st.caption("Top Asks (Ascending)")
    st.dataframe(
        pd.DataFrame([{"price": float(lvl.price), "qty": float(lvl.quantity), "notional_usd": float(lvl.notional_value)} for lvl in ob.asks[:15]]),
        use_container_width=True, hide_index=True,
    )
