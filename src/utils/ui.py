"""Shared dark-terminal theme CSS, sidebar controls, mode badge, and Plotly helpers."""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

from src.config import SUPPORTED_SYMBOLS
from src.ingestion import MarketDataService, generate_demo_portfolio
from src.portfolio import PortfolioLedger
from src.storage import DatabaseManager

INDEPENDENT_DISCLAIMER = (
    "QuantDepth is an independent quantitative research and simulated execution platform. "
    "It is not affiliated with QuantDepth.com or any cryptocurrency exchange. "
    "It does not execute real trades or provide investment advice."
)

DARK_CSS = """
<style>
  .stApp {
    background-color: #0b0f19;
    color: #e5e7eb;
  }
  [data-testid="stSidebar"] {
    background-color: #0f172a;
    border-right: 1px solid #1e293b;
  }
  .cq-card {
    background: #131926;
    border: 1px solid #1f2937;
    border-radius: 8px;
    padding: 14px 16px;
    margin-bottom: 10px;
  }
  .cq-kpi-label {
    font-size: 0.72rem;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #94a3b8;
    margin-bottom: 4px;
  }
  .cq-kpi-value {
    font-size: 1.45rem;
    font-weight: 700;
    color: #f8fafc;
    font-variant-numeric: tabular-nums;
  }
  .cq-kpi-sub {
    font-size: 0.76rem;
    margin-top: 2px;
    color: #94a3b8;
  }
  .cq-pos { color: #10b981; }
  .cq-neg { color: #ef4444; }
  .cq-accent { color: #22d3ee; }
  .cq-badge-live {
    display: inline-block;
    padding: 3px 10px;
    border-radius: 999px;
    background: rgba(16, 185, 129, 0.16);
    border: 1px solid #10b981;
    color: #34d399;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.06em;
  }
  .cq-badge-cached {
    display: inline-block;
    padding: 3px 10px;
    border-radius: 999px;
    background: rgba(245, 158, 11, 0.16);
    border: 1px solid #f59e0b;
    color: #fbbf24;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.06em;
  }
  .cq-badge-offline {
    display: inline-block;
    padding: 3px 10px;
    border-radius: 999px;
    background: rgba(34, 211, 238, 0.14);
    border: 1px solid #22d3ee;
    color: #67e8f9;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.06em;
  }
  .cq-section {
    font-size: 0.95rem;
    font-weight: 600;
    color: #cbd5e1;
    border-bottom: 1px solid #1e293b;
    padding-bottom: 4px;
    margin: 14px 0 8px 0;
  }
  div[data-testid="stMetric"] {
    background: #131926;
    border: 1px solid #1f2937;
    border-radius: 8px;
    padding: 10px 14px;
  }
</style>
"""


def get_session_id() -> str:
    if "cq_session_id" not in st.session_state:
        st.session_state["cq_session_id"] = uuid.uuid4().hex[:16]
    return str(st.session_state["cq_session_id"])


def get_session_export_dir() -> Path:
    """Return an isolated per-session writable directory for generated reports."""
    out_dir = Path(tempfile.gettempdir()) / "quantdepth_sessions" / get_session_id() / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def get_services() -> tuple[MarketDataService, DatabaseManager]:
    if "market_service" not in st.session_state:
        st.session_state["market_service"] = MarketDataService()
    if "db_manager" not in st.session_state:
        # Isolate SQLite storage per visitor session inside a writable temp directory
        sess_db = Path(tempfile.gettempdir()) / "quantdepth_sessions" / get_session_id() / "quantdepth.db"
        db = DatabaseManager(db_path=sess_db)
        db.seed_reference_data()
        st.session_state["db_manager"] = db
    if "portfolio_ledger" not in st.session_state:
        st.session_state["portfolio_ledger"] = PortfolioLedger(generate_demo_portfolio())
    return st.session_state["market_service"], st.session_state["db_manager"]


def apply_terminal_layout(page_title: str, subtitle: str = "") -> dict:
    """Configure page chrome, CSS, global sidebar controls, and prominent data-mode badge."""
    st.markdown(DARK_CSS, unsafe_allow_html=True)
    market_svc, _ = get_services()

    with st.sidebar:
        st.markdown("### 📊 QuantDepth")
        st.caption("*Understand market liquidity. Measure execution costs. Optimize simulated trade execution.*")

        mode_label = st.radio(
            "Data Mode",
            ["Offline Demonstration", "Live Market Data"],
            index=0 if st.session_state.get("data_mode", "offline") == "offline" else 1,
            key="global_mode_radio",
        )
        mode = "offline" if mode_label == "Offline Demonstration" else "live"
        st.session_state["data_mode"] = mode

        symbol = st.selectbox(
            "Trading Pair",
            SUPPORTED_SYMBOLS,
            index=SUPPORTED_SYMBOLS.index(st.session_state.get("global_symbol", "BTC/USD")),
            key="global_symbol_select",
        )
        st.session_state["global_symbol"] = symbol

        ex_options = market_svc.available_exchanges(mode)
        default_ex = [e for e in st.session_state.get("global_exchanges", ex_options) if e in ex_options] or ex_options
        selected_exchanges = st.multiselect(
            "Exchanges",
            ex_options,
            default=default_ex,
            key=f"global_exch_{mode}",
        )
        if not selected_exchanges:
            selected_exchanges = ex_options
        st.session_state["global_exchanges"] = selected_exchanges

        interval = st.selectbox(
            "Candle Interval",
            ["1m", "5m", "15m", "1h", "4h", "1d"],
            index=3,
            key="global_interval_select",
        )
        st.session_state["global_interval"] = interval

        taker_fee_bps = st.number_input(
            "Default Taker Fee (bps)",
            min_value=0.0,
            max_value=100.0,
            value=float(st.session_state.get("global_fee_bps", 10.0)),
            step=1.0,
            key="global_fee_bps_input",
        )
        st.session_state["global_fee_bps"] = taker_fee_bps

        st.divider()
        col_a, col_b = st.columns(2)
        if col_a.button("🔄 Refresh", use_container_width=True):
            market_svc.clear_cache()
            st.rerun()
        if col_b.button("♻ Reset Demo", use_container_width=True):
            st.session_state["portfolio_ledger"] = PortfolioLedger(generate_demo_portfolio())
            market_svc.clear_cache()
            st.toast("Demonstration state reset to deterministic baseline.")
            st.rerun()

        st.caption("Independent research • Read-only • No API keys • Simulated only")
        st.caption("Session-isolated demo: storage resets across sessions.")

    # Header bar with prominent mode indicator
    if mode == "offline":
        badge_html = '<span class="cq-badge-offline">OFFLINE DEMONSTRATION — SYNTHETIC DATA</span>'
    else:
        badge_html = '<span class="cq-badge-live">LIVE MARKET DATA — PUBLIC READ-ONLY API</span>'

    st.markdown(
        f"""
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;border-bottom:1px solid #1e293b;padding-bottom:8px;">
          <div>
            <h2 style="margin:0;color:#f8fafc;font-size:1.55rem;">{page_title}</h2>
            <div style="color:#94a3b8;font-size:0.84rem;">{subtitle}</div>
          </div>
          <div>{badge_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    return {
        "mode": mode,
        "symbol": symbol,
        "exchanges": selected_exchanges,
        "interval": interval,
        "taker_fee_rate": taker_fee_bps / 10000.0,
        "taker_fee_bps": taker_fee_bps,
    }


def kpi_card(label: str, value: str, sub: str = "", tone: str = "neutral") -> str:
    cls = {"pos": "cq-pos", "neg": "cq-neg", "accent": "cq-accent"}.get(tone, "")
    return f"""
    <div class="cq-card">
      <div class="cq-kpi-label">{label}</div>
      <div class="cq-kpi-value {cls}">{value}</div>
      <div class="cq-kpi-sub">{sub}</div>
    </div>
    """


def plotly_dark_layout(fig: go.Figure, title: str = "", height: int = 380) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, font=dict(size=13, color="#e2e8f0"), x=0.0, y=0.96) if title else None,
        template="plotly_dark",
        paper_bgcolor="#131926",
        plot_bgcolor="#0f172a",
        height=height,
        margin=dict(l=44, r=20, t=54 if title else 24, b=68),
        font=dict(color="#cbd5e1", size=11),
        legend=dict(
            bgcolor="rgba(0,0,0,0)",
            orientation="h",
            title_text="",
            yanchor="top",
            y=-0.26,
            xanchor="center",
            x=0.5,
        ),
        xaxis=dict(gridcolor="#1e293b", zerolinecolor="#334155"),
        yaxis=dict(gridcolor="#1e293b", zerolinecolor="#334155"),
    )
    return fig
