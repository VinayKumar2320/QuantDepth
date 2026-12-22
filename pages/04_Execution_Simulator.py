"""Page 4: Trade Execution Simulator."""

from decimal import Decimal

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from src.execution import compute_size_impact_curve, simulate_order_execution
from src.models import OrderSide, OrderType
from src.utils.ui import apply_terminal_layout, get_services, kpi_card, plotly_dark_layout

st.set_page_config(page_title="Execution Simulator | CryptoQuant", page_icon="⚙️", layout="wide")
ctx = apply_terminal_layout(
    "Trade Execution Simulator",
    "Read-only L2 book-walking simulation with exact Decimal precision, fees, slippage & partial fills",
)
market_svc, db = get_services()

books, errors = market_svc.fetch_order_books(ctx["symbol"], ctx["exchanges"], limit=60, mode=ctx["mode"])
if errors:
    st.warning(f"Exchange errors: {errors}")
if not books:
    st.error("No order book available.")
    st.stop()

c_cfg1, c_cfg2, c_cfg3, c_cfg4 = st.columns(4)
exch = c_cfg1.selectbox("Exchange", list(books.keys()))
side = c_cfg2.selectbox("Side", ["buy", "sell"])
order_type = c_cfg3.selectbox("Order Type", ["market", "limit"])
fee_bps = c_cfg4.number_input("Fee Rate (bps)", min_value=0.0, max_value=200.0, value=float(ctx["taker_fee_bps"]), step=1.0)

ob = books[exch]
ref_px = float(ob.best_ask if side == "buy" else ob.best_bid) if (ob.best_ask and ob.best_bid) else 100.0

c_sz1, c_sz2, c_sz3, c_sz4 = st.columns(4)
size_mode = c_sz1.radio("Size By", ["Base Quantity", "Quote Notional (USD)"], horizontal=True)
if size_mode == "Base Quantity":
    default_q = 5.0 if "BTC" in ctx["symbol"] else (50.0 if "ETH" in ctx["symbol"] else 500.0)
    req_qty = c_sz2.number_input("Requested Quantity", min_value=0.0001, value=default_q, step=default_q / 5)
    req_notional = None
else:
    req_notional = c_sz2.number_input("Requested Notional ($)", min_value=10.0, value=250_000.0, step=25_000.0)
    req_qty = None

limit_px = None
if order_type == "limit":
    default_lim = round(ref_px * (1.0005 if side == "buy" else 0.9995), 2)
    limit_px = c_sz3.number_input("Limit Price", min_value=0.0001, value=default_lim)
bench_type = c_sz4.selectbox("Benchmark", ["best_top", "mid_price"])

res = simulate_order_execution(
    order_book=ob,
    side=OrderSide(side),
    requested_quantity=req_qty,
    requested_notional=req_notional,
    order_type=OrderType(order_type),
    limit_price=limit_px,
    fee_rate=Decimal(str(fee_bps / 10000.0)),
    benchmark_type=bench_type,
)

# Persist simulated order to SQLite
db.save_execution_result(res.model_dump(mode="json"))

for note in res.notes:
    st.warning(note)

k1, k2, k3, k4, k5 = st.columns(5)
k1.markdown(kpi_card("Fill Rate", f"{float(res.fill_rate) * 100:.1f}%", f"{float(res.executed_quantity):,.4f} / {float(res.requested_quantity):,.4f}", "pos" if not res.is_partial_fill else "neg"), unsafe_allow_html=True)
k2.markdown(kpi_card("Avg Exec Price", f"${float(res.average_execution_price):,.2f}" if res.average_execution_price else "N/A", f"Bench: ${float(res.benchmark_price):,.2f}" if res.benchmark_price else ""), unsafe_allow_html=True)
k3.markdown(kpi_card("Slippage", f"{float(res.slippage_bps):.2f} bps", f"${float(res.slippage_dollars):,.2f}", "neg" if res.slippage_bps > 15 else "neutral"), unsafe_allow_html=True)
k4.markdown(kpi_card("Trading Fees", f"${float(res.fees):,.2f}", f"{fee_bps:.1f} bps"), unsafe_allow_html=True)
if side == "buy":
    k5.markdown(kpi_card("Total Buy Cost", f"${float(res.total_cost):,.2f}", f"All-in: {float(res.all_in_cost_bps):.2f} bps", "accent"), unsafe_allow_html=True)
else:
    k5.markdown(kpi_card("Net Sell Proceeds", f"${float(res.net_proceeds or 0):,.2f}", f"All-in drag: {float(res.all_in_cost_bps):.2f} bps", "accent"), unsafe_allow_html=True)

# Waterfall cost breakdown & size curve
c1, c2 = st.columns(2)
with c1:
    wf = go.Figure(
        go.Waterfall(
            name="Cost Breakdown",
            orientation="v",
            measure=["relative", "relative", "relative", "total"],
            x=["Half-Spread Cost", "Book-Walking Cost", "Trading Fees", "Total Execution Friction"],
            y=[float(res.spread_cost), float(res.book_walking_cost), float(res.fees), 0],
            connector={"line": {"color": "#334155"}},
            increasing={"marker": {"color": "#f59e0b"}},
            totals={"marker": {"color": "#22d3ee"}},
        )
    )
    plotly_dark_layout(wf, "Execution Cost Decomposition (USD, No Double-Counting)", 320)
    st.plotly_chart(wf, use_container_width=True)
with c2:
    base_s = float(req_qty) if req_qty else max(1.0, float(res.requested_quantity))
    sizes = [round(base_s * m, 4) for m in (0.2, 0.5, 1.0, 2.0, 4.0, 6.0, 10.0)]
    curve = compute_size_impact_curve(ob, side, sizes, Decimal(str(fee_bps / 10000.0)))
    sc_fig = px.line(curve, x="order_size", y=["slippage_bps", "all_in_cost_bps"], markers=True, color_discrete_sequence=["#f59e0b", "#22d3ee"])
    plotly_dark_layout(sc_fig, "Slippage & All-In Cost vs Order Size", 320)
    st.plotly_chart(sc_fig, use_container_width=True)

st.markdown('<div class="cq-section">Fill-by-Fill L2 Consumption Ledger</div>', unsafe_allow_html=True)
if res.fills:
    fdf = pd.DataFrame(
        [
            {
                "fill_id": f.fill_id,
                "level": f.level_index + 1,
                "price": float(f.price),
                "quantity": float(f.quantity),
                "notional_usd": float(f.notional),
                "fee_usd": float(f.fee),
            }
            for f in res.fills
        ]
    )
    st.dataframe(fdf, use_container_width=True, hide_index=True)
