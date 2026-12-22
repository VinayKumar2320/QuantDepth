"""Page 6: Smart Order Routing Simulator."""

import pandas as pd
import plotly.express as px
import streamlit as st
from src.routing import simulate_smart_order_routing
from src.utils.ui import apply_terminal_layout, get_services, kpi_card, plotly_dark_layout

st.set_page_config(page_title="Smart Order Routing | CryptoQuant", page_icon="🧭", layout="wide")
ctx = apply_terminal_layout(
    "Smart Order Routing Simulator",
    "Fee-adjusted greedy L2 routing across venues vs single-venue and equal-split baselines",
)
market_svc, _ = get_services()

books, errors = market_svc.fetch_order_books(ctx["symbol"], ctx["exchanges"], limit=60, mode=ctx["mode"])
if errors:
    st.warning(f"Exchange errors: {errors}")
if not books:
    st.stop()

st.info("Theoretical snapshot-based simulation only. Does not guarantee live fill execution or claim arbitrage profitability.")

c1, c2, c3 = st.columns(3)
side = c1.selectbox("Side", ["buy", "sell"])
default_q = 12.0 if "BTC" in ctx["symbol"] else 120.0
qty = c2.number_input("Total Order Quantity", min_value=0.01, value=default_q, step=1.0)
min_sz = c3.number_input("Min Venue Order Size", min_value=0.0, value=0.0, step=0.1)

sor_res = simulate_smart_order_routing(
    order_books=books,
    side=side,
    requested_quantity=qty,
    min_order_size=min_sz,
    target_quote_currency=ctx["symbol"].split("/")[1],
)

if sor_res["excluded_exchanges"]:
    st.warning(f"Excluded venues: {sor_res['excluded_exchanges']}")

s = sor_res["sor"]
bs = sor_res["best_single_venue"]
eq = sor_res["equal_split"]

k1, k2, k3, k4 = st.columns(4)
k1.markdown(kpi_card("SOR Filled Qty", f"{s['filled_qty']:,.4f}", f"Unfilled: {s['unfilled_qty']:,.4f}", "accent"), unsafe_allow_html=True)
k2.markdown(kpi_card("SOR Avg Price", f"${s['avg_price']:,.2f}", f"Fees: ${s['fees']:,.2f}"), unsafe_allow_html=True)
k3.markdown(kpi_card("Savings vs Best Single", f"${sor_res['savings_vs_best_single_usd']:,.2f}", f"{sor_res['savings_vs_best_single_bps']:.2f} bps", "pos" if sor_res["savings_vs_best_single_usd"] > 0 else "neutral"), unsafe_allow_html=True)
k4.markdown(kpi_card("Best Single Venue", str(bs["exchange"]), f"Filled: {bs['filled_qty']:,.4f}"), unsafe_allow_html=True)

comp_rows = pd.DataFrame(
    [
        {"Approach": "Best Single Venue", "Filled Qty": bs["filled_qty"], "Avg Price": bs["avg_price"], "Fees ($)": bs["fees"], "Total Cost / Proceeds ($)": bs["total_cost_or_proceeds"]},
        {"Approach": "Equal Split", "Filled Qty": eq["filled_qty"], "Avg Price": eq["avg_price"], "Fees ($)": eq["fees"], "Total Cost / Proceeds ($)": eq["total_cost_or_proceeds"]},
        {"Approach": "Greedy Fee-Adjusted SOR", "Filled Qty": s["filled_qty"], "Avg Price": s["avg_price"], "Fees ($)": s["fees"], "Total Cost / Proceeds ($)": s["total_cost_or_proceeds"]},
    ]
)
st.markdown('<div class="cq-section">Routing Approach Comparison</div>', unsafe_allow_html=True)
st.dataframe(comp_rows, use_container_width=True, hide_index=True)

alloc_df = pd.DataFrame(s["allocations"])
if not alloc_df.empty:
    cc1, cc2 = st.columns(2)
    with cc1:
        fig = px.pie(alloc_df, names="exchange", values="filled_qty", hole=0.5, color_discrete_sequence=["#22d3ee", "#10b981", "#f59e0b", "#818cf8"])
        plotly_dark_layout(fig, "SOR Allocation Share by Exchange", 300)
        st.plotly_chart(fig, use_container_width=True)
    with cc2:
        st.dataframe(alloc_df, use_container_width=True, hide_index=True)
