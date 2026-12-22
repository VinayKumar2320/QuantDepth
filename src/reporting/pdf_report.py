"""Institutional PDF research report generator using ReportLab."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _df_to_table(df: pd.DataFrame, max_rows: int = 12, max_cols: int = 7) -> Table:
    if df.empty:
        return Table([["No data available"]], colWidths=[6.8 * inch])
    sub = df.iloc[:max_rows, :max_cols].copy()
    headers = [str(c).replace("_", " ").title() for c in sub.columns]
    rows = [headers]
    for r in sub.itertuples(index=False):
        fmt_row = []
        for v in r:
            if isinstance(v, float):
                fmt_row.append("N/A" if pd.isna(v) else f"{v:,.3f}")
            else:
                s = str(v)
                fmt_row.append(s[:28] + "..." if len(s) > 31 else s)
        rows.append(fmt_row)
    col_w = (7.1 * inch) / max(1, len(headers))
    tbl = Table(rows, colWidths=[col_w] * len(headers), repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#22d3ee")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.whitesmoke, colors.HexColor("#e2e8f0")]),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#94a3b8")),
                ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return tbl


def generate_pdf_report(
    output_path: Path | str,
    title: str,
    data_mode: str,
    liquidity_df: pd.DataFrame,
    exchange_comp_df: pd.DataFrame,
    portfolio_summary: dict[str, Any],
    risk_metrics: dict[str, Any],
    backtest_summary_df: pd.DataFrame,
    tca_summary: dict[str, Any],
    anomalies_df: pd.DataFrame,
) -> Path:
    """Build a crisp multi-section research PDF report."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(out),
        pagesize=letter,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "CQTitle", parent=styles["Heading1"], textColor=colors.HexColor("#0f172a"), fontSize=18, spaceAfter=4
    )
    h2_style = ParagraphStyle(
        "CQH2", parent=styles["Heading2"], textColor=colors.HexColor("#0891b2"), fontSize=12, spaceBefore=10, spaceAfter=4
    )
    body_style = ParagraphStyle("CQBody", parent=styles["Normal"], fontSize=9, leading=12.5)
    meta_style = ParagraphStyle("CQMeta", parent=styles["Normal"], fontSize=8, textColor=colors.HexColor("#475569"))

    ts = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    story: list[Any] = [
        Paragraph(title, title_style),
        Paragraph(f"Generated: {ts} | Data Mode: <b>{data_mode.upper()}</b> | Read-Only Quantitative Research Report", meta_style),
        Spacer(1, 8),
        Paragraph("1. Executive Summary", h2_style),
        Paragraph(
            f"CryptoQuant evaluates multi-exchange cryptocurrency liquidity, simulated trade execution costs, "
            f"portfolio risk, strategy backtesting, and market data anomalies. This report reflects "
            f"<b>{data_mode.upper()}</b> inputs only; all orders and portfolio holdings are simulated. "
            f"Gross portfolio exposure: <b>${portfolio_summary.get('gross_exposure_usd', 0):,.2f}</b> | "
            f"Net P&L: <b>${portfolio_summary.get('total_pnl_usd', 0):,.2f}</b> | "
            f"TCA avg IS: <b>{tca_summary.get('avg_is_bps', 0):.2f} bps</b> | "
            f"Anomalies flagged: <b>{len(anomalies_df)}</b>.",
            body_style,
        ),
        Paragraph("2. Liquidity Intelligence Comparison", h2_style),
        _df_to_table(
            liquidity_df[["exchange", "symbol", "best_bid", "best_ask", "spread_bps", "depth_10bps_usd", "imbalance_10bps"]]
            if not liquidity_df.empty and {"exchange", "symbol", "best_bid", "best_ask", "spread_bps", "depth_10bps_usd", "imbalance_10bps"}.issubset(liquidity_df.columns)
            else liquidity_df
        ),
        Paragraph("3. Multi-Exchange Execution Cost Comparison", h2_style),
        _df_to_table(
            exchange_comp_df[["rank", "exchange", "filled_qty", "fill_pct", "avg_exec_price", "fees_usd", "total_cost_usd"]]
            if not exchange_comp_df.empty and {"rank", "exchange", "filled_qty", "fill_pct", "avg_exec_price", "fees_usd", "total_cost_usd"}.issubset(exchange_comp_df.columns)
            else exchange_comp_df
        ),
        Paragraph("4. Simulated Portfolio & Risk Metrics", h2_style),
        Paragraph(
            f"Annualized Volatility: <b>{(risk_metrics.get('annualized_volatility') or 0) * 100:.2f}%</b> | "
            f"Historical VaR: <b>{(risk_metrics.get('historical_var') or 0) * 100:.2f}%</b> | "
            f"CVaR: <b>{(risk_metrics.get('expected_shortfall_cvar') or 0) * 100:.2f}%</b> | "
            f"Sharpe: <b>{risk_metrics.get('sharpe_ratio') if risk_metrics.get('sharpe_ratio') is not None else 'N/A'}</b> | "
            f"Max Drawdown: <b>{(risk_metrics.get('max_drawdown') or 0) * 100:.2f}%</b>",
            body_style,
        ),
        Spacer(1, 4),
        _df_to_table(
            portfolio_summary.get("positions_df", pd.DataFrame())[
                ["asset", "exchange", "direction", "quantity", "entry_price", "mark_price", "total_pnl"]
            ]
            if not portfolio_summary.get("positions_df", pd.DataFrame()).empty
            else pd.DataFrame()
        ),
        Paragraph("5. Historical Strategy Backtesting (Net of Fees & Slippage)", h2_style),
        _df_to_table(
            backtest_summary_df[["strategy", "net_return", "gross_return", "sharpe_ratio", "max_drawdown", "num_trades", "total_fees"]]
            if not backtest_summary_df.empty and {"strategy", "net_return", "gross_return", "sharpe_ratio", "max_drawdown", "num_trades", "total_fees"}.issubset(backtest_summary_df.columns)
            else backtest_summary_df
        ),
        Paragraph("6. Detected Market Anomalies & Data Quality", h2_style),
        _df_to_table(
            anomalies_df[["anomaly_type", "exchange", "severity", "classification", "evidence_quality"]]
            if not anomalies_df.empty and {"anomaly_type", "exchange", "severity", "classification", "evidence_quality"}.issubset(anomalies_df.columns)
            else anomalies_df,
            max_rows=10,
        ),
        Paragraph("7. Methodology, Assumptions & Limitations", h2_style),
        Paragraph(
            "• Exact Decimal arithmetic is used for spreads, depth, fill-by-fill execution, slippage, and fees.<br/>"
            "• Backtests shift signals by 1 bar so decisions at bar t execute at bar t+1 open (zero look-ahead bias).<br/>"
            "• TCA uses backward-only timestamp joins (merge_asof) for arrival-price benchmarks.<br/>"
            "• Offline mode uses deterministic synthetic datasets and is explicitly labeled as such.<br/>"
            "• No real trades, wallets, or exchange credentials are used anywhere in CryptoQuant.<br/>"
            "• CryptoQuant is an independent quantitative research and simulated execution platform; it is not affiliated with CryptoQuant.com or any cryptocurrency exchange.<br/>"
            "• Historical backtest performance does not guarantee future results or constitute investment advice.",
            body_style,
        ),
    ]
    doc.build(story)
    return out
