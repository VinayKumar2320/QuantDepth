"""Page 7: Transaction Cost Analysis (TCA)."""

import pandas as pd
import plotly.express as px
import streamlit as st
from src.config import settings
from src.ingestion import generate_demo_tca_datasets
from src.tca import analyze_tca
from src.utils.ui import apply_terminal_layout, kpi_card, plotly_dark_layout

st.set_page_config(page_title="TCA | CryptoQuant", page_icon="🔬", layout="wide")
ctx = apply_terminal_layout(
    "Transaction Cost Analysis (TCA)",
    "Timestamp-aware merge_asof arrival-price benchmarks, implementation shortfall & root-cause diagnostics",
)

data_src_choice = st.radio(
    "TCA Dataset Source",
    ["Synthetic Sample Dataset (Labeled Demo)", "Upload Custom CSV Files"],
    horizontal=True,
)

if data_src_choice.startswith("Synthetic"):
    orders_df, execs_df, quotes_df = generate_demo_tca_datasets()
    st.caption("Dataset: **SYNTHETIC DEMONSTRATION DATA** (36 orders, multi-fill executions, arrival quotes).")
    dl1, dl2, dl3 = st.columns(3)
    dl1.download_button("⬇ Sample Orders CSV", orders_df.to_csv(index=False), "synthetic_tca_orders.csv", "text/csv")
    dl2.download_button("⬇ Sample Executions CSV", execs_df.to_csv(index=False), "synthetic_tca_executions.csv", "text/csv")
    dl3.download_button("⬇ Sample Quotes CSV", quotes_df.to_csv(index=False), "synthetic_tca_quotes.csv", "text/csv")
else:
    u1, u2, u3 = st.columns(3)
    st.warning("Public Demo Notice: Do **not** upload confidential or proprietary trading records. Uploads are processed in memory only and never persisted to disk.")
    f_ord = u1.file_uploader("Orders CSV", type=["csv"])
    f_exc = u2.file_uploader("Executions CSV", type=["csv"])
    f_qte = u3.file_uploader("Market Quotes CSV (optional)", type=["csv"])
    if not f_ord or not f_exc:
        st.info("Upload both Orders and Executions CSV files to run custom TCA.")
        st.stop()
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if f_ord.size > max_bytes or f_exc.size > max_bytes or (f_qte and f_qte.size > max_bytes):
        st.error(f"Uploaded file exceeds {settings.max_upload_size_mb} MB safety limit.")
        st.stop()
    orders_df = pd.read_csv(f_ord)
    execs_df = pd.read_csv(f_exc)
    quotes_df = pd.read_csv(f_qte) if f_qte else None

try:
    res = analyze_tca(orders_df, execs_df, quotes_df)
except Exception as exc:
    st.error(f"TCA validation failed: {exc}")
    st.stop()

sm = res["summary"]
k1, k2, k3, k4, k5 = st.columns(5)
k1.markdown(kpi_card("Avg Slippage", f"{sm['avg_slippage_bps']:.2f} bps", f"Median: {sm['median_slippage_bps']:.2f} bps", "accent"), unsafe_allow_html=True)
k2.markdown(kpi_card("Avg IS", f"{sm['avg_is_bps']:.2f} bps", f"Total: ${sm['total_is_usd']:,.2f}"), unsafe_allow_html=True)
k3.markdown(kpi_card("Fill Rate", f"{sm['avg_fill_rate_pct']:.1f}%", f"{sm['partial_fill_orders']} partial orders", "pos" if sm["partial_fill_orders"] == 0 else "neg"), unsafe_allow_html=True)
k4.markdown(kpi_card("Total Fees", f"${sm['total_fees_usd']:,.2f}", f"Notional: ${sm['total_notional_usd']:,.0f}"), unsafe_allow_html=True)
k5.markdown(kpi_card("Avg Latency", f"{sm['avg_exec_latency_ms'] or 0:.0f} ms", f"{sm['num_diagnostics']} diagnostics"), unsafe_allow_html=True)

odf = res["orders"]
c1, c2 = st.columns(2)
with c1:
    fig = px.histogram(odf, x="slippage_bps", nbins=20, color_discrete_sequence=["#22d3ee"])
    plotly_dark_layout(fig, "Execution Slippage Distribution (bps)", 300)
    st.plotly_chart(fig, use_container_width=True)
with c2:
    fig2 = px.bar(res["by_exchange"], x="exchange", y=["avg_slippage_bps", "avg_fee_bps"], barmode="stack", color_discrete_sequence=["#f59e0b", "#22d3ee"])
    plotly_dark_layout(fig2, "Implementation Shortfall Breakdown by Exchange (bps)", 300)
    st.plotly_chart(fig2, use_container_width=True)

c3, c4 = st.columns(2)
with c3:
    fig3 = px.scatter(odf, x="exec_latency_ms", y="slippage_bps", color="exchange", size="gross_notional", hover_data=["order_id", "asset"])
    plotly_dark_layout(fig3, "Execution Latency (ms) vs Slippage (bps)", 300)
    st.plotly_chart(fig3, use_container_width=True)
with c4:
    fig4 = px.bar(res["by_asset"], x="asset", y="avg_is_bps", color="asset", color_discrete_sequence=["#10b981", "#22d3ee", "#818cf8"])
    plotly_dark_layout(fig4, "Avg Implementation Shortfall by Asset (bps)", 300)
    st.plotly_chart(fig4, use_container_width=True)

st.markdown('<div class="cq-section">Automated Diagnostic Investigation Findings</div>', unsafe_allow_html=True)
st.caption("Diagnoses present observed evidence and candidate explanations — never unproven causal claims.")
if res["diagnostics"]:
    st.dataframe(pd.DataFrame(res["diagnostics"]), use_container_width=True, hide_index=True)

st.markdown('<div class="cq-section">Order-Level TCA Ledger</div>', unsafe_allow_html=True)
cols = [c for c in ["order_id", "exchange", "asset", "side", "order_type", "requested_quantity", "filled_qty", "fill_rate", "arrival_price", "avg_exec_price", "slippage_bps", "effective_spread_bps", "total_fees", "implementation_shortfall_usd", "opportunity_cost_usd", "exec_latency_ms"] if c in odf.columns]
st.dataframe(odf[cols], use_container_width=True, hide_index=True)
