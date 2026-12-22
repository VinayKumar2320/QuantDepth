"""Page 5: Multi-Exchange Execution Comparison."""

import plotly.express as px
import streamlit as st
from src.config import DEFAULT_EXCHANGE_FEES
from src.execution import compare_exchange_execution
from src.utils.ui import apply_terminal_layout, get_services, plotly_dark_layout

st.set_page_config(page_title="Exchange Comparison | CryptoQuant", page_icon="⚖️", layout="wide")
ctx = apply_terminal_layout(
    "Multi-Exchange Execution Comparison",
    "Rank exchanges on identical order size — full fills are strictly ranked ahead of partial fills",
)
market_svc, _ = get_services()

books, errors = market_svc.fetch_order_books(ctx["symbol"], ctx["exchanges"], limit=60, mode=ctx["mode"])
if errors:
    st.warning(f"Exchange errors: {errors}")
if not books:
    st.stop()

c1, c2 = st.columns(2)
side = c1.selectbox("Order Side", ["buy", "sell"])
default_q = 5.0 if "BTC" in ctx["symbol"] else 50.0
qty = c2.number_input("Comparable Order Size (Base Asset)", min_value=0.001, value=default_q, step=1.0)

st.markdown('<div class="cq-section">Editable Venue Taker Fee Assumptions (bps)</div>', unsafe_allow_html=True)
fee_cols = st.columns(len(books))
fee_overrides = {}
for i, ex_id in enumerate(books.keys()):
    def_bps = float(DEFAULT_EXCHANGE_FEES.get(ex_id, {}).get("taker", 0.0010)) * 10000.0
    fee_overrides[ex_id] = fee_cols[i].number_input(f"{ex_id}", min_value=0.0, max_value=200.0, value=def_bps, step=1.0) / 10000.0

comp = compare_exchange_execution(books, side=side, requested_quantity=qty, fee_overrides=fee_overrides)
st.dataframe(comp, use_container_width=True, hide_index=True)

if not comp.empty:
    top = comp.iloc[0]
    st.success(f"**Rank #1: `{top['exchange']}`** — {top['ranking_reason']} (Fill: {top['fill_pct']:.1f}%, Avg Px: ${top['avg_exec_price']:,.2f}, Fees: ${top['fees_usd']:,.2f})")

    cc1, cc2 = st.columns(2)
    with cc1:
        y_col = "total_cost_usd" if side == "buy" else "net_proceeds_usd"
        fig = px.bar(comp, x="exchange", y=y_col, color="is_full_fill", text_auto=",.0f", color_discrete_map={True: "#10b981", False: "#ef4444"})
        plotly_dark_layout(fig, f"{'All-In Purchase Cost' if side == 'buy' else 'Net Sale Proceeds'} (USD)", 320)
        st.plotly_chart(fig, use_container_width=True)
    with cc2:
        fig2 = px.bar(comp, x="exchange", y=["slippage_bps", "fee_rate_bps"], barmode="stack", color_discrete_sequence=["#f59e0b", "#22d3ee"])
        plotly_dark_layout(fig2, "Execution Friction Composition (bps)", 320)
        st.plotly_chart(fig2, use_container_width=True)
