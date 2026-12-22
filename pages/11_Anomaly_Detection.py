"""Page 11: Market Anomaly Detection."""

import plotly.express as px
import streamlit as st
from src.anomalies import detect_anomalies, events_to_df
from src.ingestion import generate_demo_anomaly_scenarios
from src.utils.ui import apply_terminal_layout, kpi_card, plotly_dark_layout

st.set_page_config(page_title="Anomaly Detection | CryptoQuant", page_icon="🚨", layout="wide")
ctx = apply_terminal_layout(
    "Market Anomaly & Data Quality Detection",
    "Distinguish genuine market moves from exchange-specific events and data quality issues",
)

scenarios = generate_demo_anomaly_scenarios()
c1, c2, c3 = st.columns([2, 1, 1])
scenario_name = c1.selectbox("Select Deterministic Scenario", list(scenarios.keys()))
z_thresh = c2.slider("Rolling Z-Score Threshold", 2.0, 6.0, 3.5, 0.25)
use_iso = c3.checkbox("Include Isolation Forest", value=False)

df = scenarios[scenario_name]
st.caption("Scenario Data Source: **SYNTHETIC DEMONSTRATION DATASET** designed to validate detector classification.")

events = detect_anomalies(df, z_threshold=z_thresh, use_isolation_forest=use_iso)
edf = events_to_df(events)

k1, k2, k3 = st.columns(3)
k1.markdown(kpi_card("Detected Events", str(len(events)), f"Scenario: {scenario_name}", "accent"), unsafe_allow_html=True)
dq_cnt = sum(1 for e in events if e.classification.value == "potential_data_quality_issue")
mk_cnt = sum(1 for e in events if e.classification.value == "potential_genuine_market_movement")
k2.markdown(kpi_card("Data Quality Issues", str(dq_cnt), "Flagged for hygiene", "neg" if dq_cnt > 0 else "pos"), unsafe_allow_html=True)
k3.markdown(kpi_card("Genuine Market Moves", str(mk_cnt), "Preserved (never auto-deleted)", "pos"), unsafe_allow_html=True)

fig = px.line(df.sort_values("timestamp"), x="timestamp", y="price", color="exchange", color_discrete_sequence=["#22d3ee", "#10b981", "#f59e0b"])
plotly_dark_layout(fig, f"Scenario Price Series — {scenario_name}", 340)
st.plotly_chart(fig, use_container_width=True)

if scenario_name in ("sudden_spread_widening", "invalid_negative_quantities"):
    col_y = "volume" if scenario_name == "invalid_negative_quantities" else None
    if col_y:
        f2 = px.bar(df, x="timestamp", y=col_y, color_discrete_sequence=["#ef4444"])
        plotly_dark_layout(f2, "Volume Series (highlighting negative/zero quantities)", 240)
        st.plotly_chart(f2, use_container_width=True)
    else:
        sp_df = df.assign(spread_bps=(df["ask"] - df["bid"]) / df["price"] * 10000.0)
        f2 = px.line(sp_df, x="timestamp", y="spread_bps", color="exchange", color_discrete_sequence=["#ef4444"])
        plotly_dark_layout(f2, "Spread Widening Series (bps)", 240)
        st.plotly_chart(f2, use_container_width=True)

st.markdown('<div class="cq-section">Investigation Report</div>', unsafe_allow_html=True)
if not edf.empty:
    st.dataframe(edf, use_container_width=True, hide_index=True)
else:
    st.success("No anomalies exceeded the active thresholds.")
