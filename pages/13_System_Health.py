"""Page 13: System Health & SQL Analytics."""

import pandas as pd
import streamlit as st
from src import __version__
from src.storage import SQL_ANALYTICS_QUERIES
from src.utils.ui import apply_terminal_layout, get_services, kpi_card

st.set_page_config(page_title="System Health | CryptoQuant", page_icon="🖥️", layout="wide")
ctx = apply_terminal_layout(
    "System Health & Observability",
    "Exchange connectivity, latency, cache hit rate, SQLite storage stats & reusable SQL analytics",
)
market_svc, db = get_services()

health_list = market_svc.get_exchange_health(mode=ctx["mode"])
cache = market_svc.get_cache_stats()
counts = db.get_table_counts()
db_kb = db.get_db_size_bytes() / 1024.0

k1, k2, k3, k4 = st.columns(4)
k1.markdown(kpi_card("Version", f"v{__version__}", f"Mode: {ctx['mode'].upper()}", "accent"), unsafe_allow_html=True)
k2.markdown(kpi_card("Cache Hit Rate", f"{cache['hit_rate'] * 100:.1f}%", f"{cache['entries']} active entries"), unsafe_allow_html=True)
k3.markdown(kpi_card("SQLite Size", f"{db_kb:,.1f} KB", f"{counts.get('order_book_snapshots', 0)} OB snapshots"), unsafe_allow_html=True)
k4.markdown(kpi_card("Simulated Orders", str(counts.get("simulated_orders", 0)), f"{counts.get('backtest_runs', 0)} backtest runs"), unsafe_allow_html=True)

st.markdown('<div class="cq-section">Exchange Connectivity Matrix</div>', unsafe_allow_html=True)
st.dataframe(pd.DataFrame([h.model_dump(mode="json") for h in health_list]), use_container_width=True, hide_index=True)

st.markdown('<div class="cq-section">Database Table Counts</div>', unsafe_allow_html=True)
st.dataframe(pd.DataFrame([{"table": k, "row_count": v} for k, v in counts.items()]), use_container_width=True, hide_index=True)

st.markdown('<div class="cq-section">Interactive SQL Analytics Runner (Read-Only)</div>', unsafe_allow_html=True)
q_name = st.selectbox("Select Analytical SQL Query", list(SQL_ANALYTICS_QUERIES.keys()))
q_meta = SQL_ANALYTICS_QUERIES[q_name]
st.caption(q_meta["description"])
st.code(q_meta["sql"], language="sql")
try:
    q_df = db.query_df(q_meta["sql"])
    st.dataframe(q_df, use_container_width=True, hide_index=True)
except Exception as exc:
    st.error(f"Query error: {exc}")
