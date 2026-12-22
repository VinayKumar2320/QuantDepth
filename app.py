"""CryptoQuant — Main Streamlit multipage entry point."""

import streamlit as st
from src.utils.ui import INDEPENDENT_DISCLAIMER, apply_terminal_layout, get_services, kpi_card

st.set_page_config(
    page_title="CryptoQuant — Execution & Risk Intelligence",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

ctx = apply_terminal_layout(
    "CryptoQuant Terminal",
    "Multi-Exchange Cryptocurrency Liquidity, Trade Execution & Quantitative Risk Intelligence Platform",
)
market_svc, db = get_services()

quotes, errors = market_svc.fetch_quotes(ctx["symbol"], ctx["exchanges"], mode=ctx["mode"])
if errors:
    st.warning(f"Exchange feed notice: {errors}")

ledger = st.session_state["portfolio_ledger"]
p_sum = ledger.summarize()

c1, c2, c3, c4 = st.columns(4)
with c1:
    st.markdown(
        kpi_card("Active Venues", str(len(quotes)), f"Mode: {ctx['mode'].upper()}", "accent"),
        unsafe_allow_html=True,
    )
with c2:
    best_mid = (
        f"${sum(float(q.mid_price) for q in quotes.values()) / len(quotes):,.2f}"
        if quotes
        else "N/A"
    )
    st.markdown(
        kpi_card(f"{ctx['symbol']} Avg Mid", best_mid, "Across active venues"),
        unsafe_allow_html=True,
    )
with c3:
    st.markdown(
        kpi_card(
            "Simulated Exposure",
            f"${p_sum['gross_exposure_usd']:,.0f}",
            f"Net: ${p_sum['net_exposure_usd']:,.0f}",
        ),
        unsafe_allow_html=True,
    )
with c4:
    tone = "pos" if p_sum["total_pnl_usd"] >= 0 else "neg"
    st.markdown(
        kpi_card(
            "Simulated Net P&L",
            f"${p_sum['total_pnl_usd']:,.2f}",
            f"Fees: ${p_sum['fees_paid_usd']:,.2f}",
            tone,
        ),
        unsafe_allow_html=True,
    )

st.markdown('<div class="cq-section">Platform Modules (Use Sidebar Navigation)</div>', unsafe_allow_html=True)

m1, m2, m3 = st.columns(3)
with m1:
    st.info("**Market & Liquidity**\n- Executive Overview\n- Live Market Intelligence\n- Liquidity Intelligence (L2 Depth)")
with m2:
    st.info("**Execution & Costs**\n- Trade Execution Simulator\n- Exchange Comparison\n- Smart Order Routing\n- Transaction Cost Analysis")
with m3:
    st.info("**Risk, Alpha & Governance**\n- Portfolio & Risk / Stress Tests\n- Strategy Backtesting (8 Strategies)\n- Market Regime Analysis\n- Anomaly Detection\n- Reports, Health & Methodology")

st.caption(
    f"{INDEPENDENT_DISCLAIMER} Offline Demonstration Mode uses deterministic synthetic datasets."
)
