"""Page 8: Simulated Portfolio & Quantitative Risk Management."""

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from src.risk import calculate_risk_metrics, compute_correlation_matrix, run_stress_tests
from src.utils.ui import apply_terminal_layout, get_services, kpi_card, plotly_dark_layout

st.set_page_config(page_title="Portfolio & Risk | CryptoQuant", page_icon="🛡️", layout="wide")
ctx = apply_terminal_layout(
    "Simulated Portfolio & Quantitative Risk",
    "Weighted-average cost accounting, 24/7 crypto VaR/CVaR/Sharpe/Sortino, correlations & stress tests",
)
market_svc, _ = get_services()
ledger = st.session_state["portfolio_ledger"]

# Mark-to-market using active feed
mark_prices = {}
for asset in ("BTC", "ETH", "SOL", "XRP", "ADA", "DOGE"):
    qs, _ = market_svc.fetch_quotes(f"{asset}/USD", ctx["exchanges"][:1], mode=ctx["mode"])
    if qs:
        mark_prices[asset] = float(next(iter(qs.values())).mid_price)

p_sum = ledger.summarize(mark_prices)

with st.expander("➕ Add Simulated Trade / Position"):
    ac1, ac2, ac3, ac4, ac5, ac6 = st.columns(6)
    a_asset = ac1.selectbox("Asset", ["BTC", "ETH", "SOL", "XRP", "ADA", "DOGE"])
    a_ex = ac2.selectbox("Exchange", ctx["exchanges"])
    a_side = ac3.selectbox("Side", ["buy", "sell"])
    a_qty = ac4.number_input("Qty", min_value=0.0001, value=0.25)
    a_px = ac5.number_input("Price ($)", min_value=0.0001, value=float(mark_prices.get(a_asset, 100.0)))
    a_fee = ac6.number_input("Fee ($)", min_value=0.0, value=0.0)
    if st.button("Apply Simulated Trade"):
        res = ledger.apply_trade(a_asset, a_ex, a_side, a_qty, a_px, a_fee)
        st.success(f"Action: {res['action']} | Realized P&L: ${res['realized_pnl']:,.2f}")
        st.rerun()

k1, k2, k3, k4 = st.columns(4)
k1.markdown(kpi_card("Gross Exposure", f"${p_sum['gross_exposure_usd']:,.2f}", f"HHI: {p_sum['concentration_hhi']:.3f}", "accent"), unsafe_allow_html=True)
k2.markdown(kpi_card("Net Exposure", f"${p_sum['net_exposure_usd']:,.2f}", "Long minus Short"), unsafe_allow_html=True)
k3.markdown(kpi_card("Unrealized P&L", f"${p_sum['unrealized_pnl_usd']:,.2f}", f"Realized: ${p_sum['realized_pnl_usd']:,.2f}", "pos" if p_sum["unrealized_pnl_usd"] >= 0 else "neg"), unsafe_allow_html=True)
k4.markdown(kpi_card("Total Net P&L", f"${p_sum['total_pnl_usd']:,.2f}", f"Fees Paid: ${p_sum['fees_paid_usd']:,.2f}", "pos" if p_sum["total_pnl_usd"] >= 0 else "neg"), unsafe_allow_html=True)

st.markdown('<div class="cq-section">Simulated Positions Ledger (Weighted Average Cost)</div>', unsafe_allow_html=True)
st.dataframe(p_sum["positions_df"], use_container_width=True, hide_index=True)

# Risk calculations
rc1, rc2, rc3 = st.columns(3)
conf = rc1.slider("VaR / CVaR Confidence", 0.90, 0.99, 0.95, 0.01)
rf = rc2.number_input("Annual Risk-Free Rate", 0.0, 0.15, 0.04, 0.005)
risk_ex = rc3.selectbox("Risk History Venue", ctx["exchanges"])

candles, c_src, _ = market_svc.fetch_candles(ctx["symbol"], risk_ex, ctx["interval"], 400, ctx["mode"])
if not candles.empty:
    rets = candles["close"].pct_change().dropna()
    rm = calculate_risk_metrics(rets, interval=ctx["interval"], confidence_level=conf, risk_free_rate_annual=rf)
    rk1, rk2, rk3, rk4, rk5 = st.columns(5)
    rk1.metric("Ann. Volatility", f"{rm['annualized_volatility'] * 100:.2f}%" if rm["annualized_volatility"] is not None else "N/A")
    rk2.metric(f"Hist. VaR ({conf:.0%})", f"{rm['historical_var'] * 100:.2f}%" if rm["historical_var"] is not None else "N/A")
    rk3.metric("Exp. Shortfall (CVaR)", f"{rm['expected_shortfall_cvar'] * 100:.2f}%" if rm["expected_shortfall_cvar"] is not None else "N/A")
    rk4.metric("Sharpe Ratio", f"{rm['sharpe_ratio']:.2f}" if rm["sharpe_ratio"] is not None else "N/A")
    rk5.metric("Max Drawdown", f"{rm['max_drawdown'] * 100:.2f}%" if rm["max_drawdown"] is not None else "N/A")

    cc1, cc2 = st.columns(2)
    with cc1:
        fig_r = px.histogram(rets * 100.0, nbins=40, color_discrete_sequence=["#22d3ee"])
        if rm["historical_var"] is not None:
            fig_r.add_vline(x=-rm["historical_var"] * 100.0, line_dash="dash", line_color="#ef4444", annotation_text="VaR")
        plotly_dark_layout(fig_r, f"{ctx['symbol']} Period Return Distribution (%) — {c_src.value.upper()}", 290)
        st.plotly_chart(fig_r, use_container_width=True)
    with cc2:
        dd = rm["drawdown_series"] * 100.0
        fig_dd = go.Figure(go.Scatter(x=candles["timestamp"].iloc[1:], y=dd, fill="tozeroy", line=dict(color="#ef4444")))
        plotly_dark_layout(fig_dd, "Historical Drawdown (%)", 290)
        st.plotly_chart(fig_dd, use_container_width=True)

# Correlation heatmap across BTC, ETH, SOL
price_frames = {}
for sym in ("BTC/USD", "ETH/USD", "SOL/USD", "XRP/USD"):
    df_s, _, _ = market_svc.fetch_candles(sym, risk_ex, ctx["interval"], 240, ctx["mode"])
    if not df_s.empty:
        price_frames[sym] = df_s
corr_df = compute_correlation_matrix(price_frames)

st.markdown('<div class="cq-section">Exposure, Correlation & Stress Testing</div>', unsafe_allow_html=True)
e1, e2 = st.columns(2)
with e1:
    if not corr_df.empty:
        fig_c = px.imshow(corr_df, text_auto=".2f", color_continuous_scale="RdBu_r", zmin=-1, zmax=1)
        plotly_dark_layout(fig_c, "Asset Return Correlation Matrix", 310)
        st.plotly_chart(fig_c, use_container_width=True)
with e2:
    stress_df = run_stress_tests(p_sum["positions_df"])
    if not stress_df.empty:
        fig_s = px.bar(stress_df, x="estimated_pnl_impact_usd", y="scenario", orientation="h", color="estimated_pnl_impact_usd", color_continuous_scale=["#ef4444", "#64748b", "#10b981"])
        plotly_dark_layout(fig_s, "Stress Test Estimated P&L Impact (USD)", 310)
        st.plotly_chart(fig_s, use_container_width=True)
        st.dataframe(stress_df, use_container_width=True, hide_index=True)
