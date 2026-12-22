"""Professional multi-sheet Excel research workbook generator using OpenPyXL."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from src.utils import sanitize_excel_cell

_HEADER_FILL = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
_ACCENT_FILL = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
_TITLE_FONT = Font(color="22D3EE", size=14, bold=True)
_SUB_FONT = Font(color="94A3B8", size=9, italic=True)
_HEADER_FONT = Font(color="FFFFFF", size=10, bold=True)
_BODY_FONT = Font(color="0F172A", size=10)


def _write_df_sheet(
    ws,
    title: str,
    subtitle: str,
    df: pd.DataFrame,
    currency_cols: set[str] | None = None,
    pct_cols: set[str] | None = None,
    bps_cols: set[str] | None = None,
    add_chart: dict[str, Any] | None = None,
) -> int:
    ws.views.sheetView[0].showGridLines = True
    ws["A1"] = sanitize_excel_cell(title)
    ws["A1"].font = _TITLE_FONT
    ws["A1"].fill = _HEADER_FILL
    ws["A2"] = sanitize_excel_cell(subtitle)
    ws["A2"].font = _SUB_FONT
    ws["A2"].fill = _ACCENT_FILL
    max_col = max(len(df.columns), 4)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_col)

    header_row = 4
    if df.empty:
        ws.cell(row=header_row, column=1, value="No records available for this snapshot.")
        return header_row + 1

    for col_idx, col_name in enumerate(df.columns, start=1):
        cell = ws.cell(row=header_row, column=col_idx, value=sanitize_excel_cell(str(col_name)))
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")

    c_cols = currency_cols or set()
    p_cols = pct_cols or set()
    b_cols = bps_cols or set()

    for r_idx, row in enumerate(df.itertuples(index=False), start=header_row + 1):
        for c_idx, val in enumerate(row, start=1):
            col_name = str(df.columns[c_idx - 1])
            if isinstance(val, (dict, list, tuple)):
                clean_val: Any = sanitize_excel_cell(str(val))
            elif pd.isna(val):
                clean_val = None
            else:
                clean_val = sanitize_excel_cell(val)
            cell = ws.cell(row=r_idx, column=c_idx, value=clean_val)
            cell.font = _BODY_FONT
            if isinstance(clean_val, (int, float)):
                if col_name in c_cols:
                    cell.number_format = "$#,##0.00"
                elif col_name in p_cols:
                    cell.number_format = "0.00%"
                elif col_name in b_cols:
                    cell.number_format = '0.00" bps"'
                else:
                    cell.number_format = "#,##0.####"

    end_row = header_row + len(df)
    ws.freeze_panes = f"A{header_row + 1}"
    ws.auto_filter.ref = f"A{header_row}:{get_column_letter(len(df.columns))}{end_row}"

    # Auto-width
    for c_idx, col_name in enumerate(df.columns, start=1):
        col_letter = get_column_letter(c_idx)
        max_len = max(
            len(str(col_name)),
            max((len(str(v)) for v in df.iloc[:50, c_idx - 1].values), default=0),
        )
        ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 42)

    # Optional conditional formatting on numeric bps/cost columns
    for col_name in b_cols:
        if col_name in df.columns:
            col_l = get_column_letter(list(df.columns).index(col_name) + 1)
            ws.conditional_formatting.add(
                f"{col_l}{header_row + 1}:{col_l}{end_row}",
                ColorScaleRule(
                    start_type="min", start_color="BBF7D0",
                    mid_type="percentile", mid_value=50, mid_color="FEF9C3",
                    end_type="max", end_color="FECACA",
                ),
            )

    if add_chart and len(df) >= 2:
        val_col_name = add_chart.get("value_col")
        cat_col_name = add_chart.get("cat_col", df.columns[0])
        if val_col_name in df.columns and cat_col_name in df.columns:
            vc = list(df.columns).index(val_col_name) + 1
            cc = list(df.columns).index(cat_col_name) + 1
            chart = BarChart()
            chart.title = add_chart.get("title", val_col_name)
            chart.y_axis.title = val_col_name
            data_ref = Reference(ws, min_col=vc, min_row=header_row, max_row=end_row)
            cats_ref = Reference(ws, min_col=cc, min_row=header_row + 1, max_row=end_row)
            chart.add_data(data_ref, titles_from_data=True)
            chart.set_categories(cats_ref)
            chart.width = 16
            chart.height = 8
            ws.add_chart(chart, f"A{end_row + 3}")

    return end_row


def generate_excel_report(
    output_path: Path | str,
    data_mode: str,
    market_overview_df: pd.DataFrame,
    exchange_comp_df: pd.DataFrame,
    order_book_df: pd.DataFrame,
    liquidity_df: pd.DataFrame,
    simulated_orders_df: pd.DataFrame,
    fills_df: pd.DataFrame,
    tca_orders_df: pd.DataFrame,
    portfolio_df: pd.DataFrame,
    risk_metrics: dict[str, Any],
    stress_df: pd.DataFrame,
    backtest_summary_df: pd.DataFrame,
    anomalies_df: pd.DataFrame,
) -> Path:
    """Create the 13-sheet institutional Excel analytics workbook."""
    wb = Workbook()
    ts_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    src_note = f"Generated: {ts_str} | Mode: {data_mode.upper()} | Simulated/read-only research data"

    # 1. Executive Summary (with live Excel formulas!)
    ws_exec = wb.active
    ws_exec.title = "Executive Summary"
    ws_exec["A1"] = "QuantDepth — Liquidity & Execution Research Workbook"
    ws_exec["A1"].font = _TITLE_FONT
    ws_exec["A1"].fill = _HEADER_FILL
    ws_exec["A2"] = src_note
    ws_exec["A2"].font = _SUB_FONT
    ws_exec["A2"].fill = _ACCENT_FILL
    ws_exec.merge_cells("A1:D1")
    ws_exec.merge_cells("A2:D2")

    summary_rows = [
        ("Data Mode", data_mode.upper(), "Explicit label: LIVE vs CACHED vs OFFLINE SYNTHETIC"),
        ("Generated Timestamp (UTC)", ts_str, "Reproducible snapshot timestamp"),
        ("Connected / Sampled Venues", len(market_overview_df), "From Market Overview sheet"),
        ("Best Spread (bps)", "=MIN('Liquidity Metrics'!G5:G20)", "Excel MIN formula on Liquidity Metrics"),
        ("Total Portfolio Gross Exposure ($)", "=SUM('Portfolio Positions'!H5:H50)", "Excel SUM on notional_usd"),
        ("Total Portfolio Unrealized P&L ($)", "=SUM('Portfolio Positions'!L5:L50)", "Excel SUM on unrealized_pnl"),
        ("Total Portfolio Fees ($)", "=SUM('Portfolio Positions'!M5:M50)", "Excel SUM on fees_paid"),
        ("Total Portfolio Net P&L ($)", "=SUM('Portfolio Positions'!N5:N50)", "Excel SUM on total_pnl"),
        ("Simulated Orders Count", "=COUNTA('Simulated Orders'!A5:A50)", "Excel COUNTA formula"),
        ("Avg Fill Notional Weighted Price ($)", "=IF(SUM('Execution Fills'!E5:E50)>0,SUMPRODUCT('Execution Fills'!D5:D50,'Execution Fills'!E5:E50)/SUM('Execution Fills'!E5:E50),0)", "Weighted avg via SUMPRODUCT"),
        ("TCA Total Fees ($)", "=SUMIFS('Transaction Cost Analysis'!M5:M100,'Transaction Cost Analysis'!B5:B100,\"<>\")", "Excel SUMIFS formula"),
        ("Detected Anomalies", len(anomalies_df), "From Market Anomalies sheet"),
        ("Portfolio Annualized Vol", risk_metrics.get("annualized_volatility"), "24/7 crypto annualization"),
        ("Portfolio Sharpe Ratio", risk_metrics.get("sharpe_ratio"), "Annualized excess return / vol"),
        ("Portfolio Max Drawdown", risk_metrics.get("max_drawdown"), "Peak-to-trough decline"),
    ]
    ws_exec.cell(row=4, column=1, value="Metric").font = _HEADER_FONT
    ws_exec.cell(row=4, column=1).fill = _HEADER_FILL
    ws_exec.cell(row=4, column=2, value="Value").font = _HEADER_FONT
    ws_exec.cell(row=4, column=2).fill = _HEADER_FILL
    ws_exec.cell(row=4, column=3, value="Formula / Source Note").font = _HEADER_FONT
    ws_exec.cell(row=4, column=3).fill = _HEADER_FILL
    for idx, (label, val, note) in enumerate(summary_rows, start=5):
        ws_exec.cell(row=idx, column=1, value=label).font = Font(bold=True)
        c_val = ws_exec.cell(row=idx, column=2, value=val if not (isinstance(val, float) and pd.isna(val)) else None)
        ws_exec.cell(row=idx, column=3, value=note).font = _SUB_FONT
        if "($)" in label:
            c_val.number_format = "$#,##0.00"
        elif "Vol" in label or "Drawdown" in label:
            c_val.number_format = "0.00%"
        elif "Spread" in label:
            c_val.number_format = '0.00" bps"'
    ws_exec.column_dimensions["A"].width = 38
    ws_exec.column_dimensions["B"].width = 22
    ws_exec.column_dimensions["C"].width = 48
    ws_exec.freeze_panes = "A5"

    # 2. Market Overview
    _write_df_sheet(
        wb.create_sheet("Market Overview"),
        "Cross-Exchange Market Overview",
        src_note,
        market_overview_df,
        currency_cols={"best_bid", "best_ask", "mid_price", "spread"},
        bps_cols={"spread_bps", "deviation_vs_median_bps"},
        add_chart={"title": "Bid-Ask Spread (bps) by Exchange", "cat_col": "exchange", "value_col": "spread_bps"},
    )
    # 3. Exchange Comparison
    _write_df_sheet(
        wb.create_sheet("Exchange Comparison"),
        "Multi-Exchange Execution Cost Comparison",
        src_note,
        exchange_comp_df,
        currency_cols={"best_bid", "best_ask", "avg_exec_price", "fees_usd", "total_cost_usd", "net_proceeds_usd"},
        bps_cols={"spread_bps", "fee_rate_bps", "slippage_bps", "all_in_cost_bps"},
        add_chart={"title": "All-in Cost (bps) by Exchange", "cat_col": "exchange", "value_col": "all_in_cost_bps"},
    )
    # 4. Order Book Depth
    _write_df_sheet(
        wb.create_sheet("Order Book Depth"),
        "Order Book Snapshot Levels",
        src_note,
        order_book_df,
        currency_cols={"price", "notional", "cum_notional"},
    )
    # 5. Liquidity Metrics
    _write_df_sheet(
        wb.create_sheet("Liquidity Metrics"),
        "Liquidity Intelligence Metrics",
        src_note,
        liquidity_df,
        currency_cols={"best_bid", "best_ask", "mid_price", "spread", "depth_5bps_usd", "depth_10bps_usd", "depth_25bps_usd", "depth_50bps_usd", "depth_100bps_usd"},
        bps_cols={"spread_bps"},
        add_chart={"title": "Depth within 10 bps ($)", "cat_col": "exchange", "value_col": "depth_10bps_usd"},
    )
    # 6. Simulated Orders
    _write_df_sheet(
        wb.create_sheet("Simulated Orders"),
        "Simulated Orders Log",
        src_note,
        simulated_orders_df,
        currency_cols={"avg_execution_price", "benchmark_price", "gross_notional", "fees", "total_cost"},
        bps_cols={"slippage_bps", "all_in_cost_bps"},
    )
    # 7. Execution Fills
    _write_df_sheet(
        wb.create_sheet("Execution Fills"),
        "Simulated Execution Fill Breakdown",
        src_note,
        fills_df,
        currency_cols={"price", "notional", "fee"},
    )
    # 8. Transaction Cost Analysis
    tca_cols = [
        c for c in [
            "order_id", "exchange", "asset", "side", "order_type", "requested_quantity",
            "filled_qty", "fill_rate", "arrival_price", "avg_exec_price", "slippage_bps",
            "effective_spread_bps", "total_fees", "implementation_shortfall_usd", "is_bps", "exec_latency_ms",
        ] if c in tca_orders_df.columns
    ]
    _write_df_sheet(
        wb.create_sheet("Transaction Cost Analysis"),
        "Transaction Cost Analysis (Arrival-Price Benchmarks)",
        src_note,
        tca_orders_df[tca_cols] if tca_cols else tca_orders_df,
        currency_cols={"arrival_price", "avg_exec_price", "total_fees", "implementation_shortfall_usd"},
        pct_cols={"fill_rate"},
        bps_cols={"slippage_bps", "effective_spread_bps", "is_bps"},
    )
    # 9. Portfolio Positions
    _write_df_sheet(
        wb.create_sheet("Portfolio Positions"),
        "Simulated Portfolio Positions",
        src_note,
        portfolio_df,
        currency_cols={"entry_price", "mark_price", "notional_usd", "exposure_usd", "realized_pnl", "unrealized_pnl", "fees_paid", "total_pnl"},
    )
    # 10. Portfolio Risk
    risk_rows = pd.DataFrame(
        [
            {"metric": "Observations", "value": risk_metrics.get("observations")},
            {"metric": "Annualized Return", "value": risk_metrics.get("annualized_return")},
            {"metric": "Annualized Volatility", "value": risk_metrics.get("annualized_volatility")},
            {"metric": "Historical VaR", "value": risk_metrics.get("historical_var")},
            {"metric": "Expected Shortfall (CVaR)", "value": risk_metrics.get("expected_shortfall_cvar")},
            {"metric": "Max Drawdown", "value": risk_metrics.get("max_drawdown")},
            {"metric": "Sharpe Ratio", "value": risk_metrics.get("sharpe_ratio")},
            {"metric": "Sortino Ratio", "value": risk_metrics.get("sortino_ratio")},
            {"metric": "Calmar Ratio", "value": risk_metrics.get("calmar_ratio")},
        ]
    )
    ws_risk = wb.create_sheet("Portfolio Risk")
    end_r = _write_df_sheet(ws_risk, "Quantitative Risk Metrics & Stress Tests", src_note, risk_rows)
    if not stress_df.empty:
        ws_risk.cell(row=end_r + 2, column=1, value="Stress Testing Scenarios").font = Font(bold=True, size=11)
        for ci, cn in enumerate(stress_df.columns, start=1):
            cell = ws_risk.cell(row=end_r + 3, column=ci, value=str(cn))
            cell.font = _HEADER_FONT
            cell.fill = _HEADER_FILL
        for ri, row in enumerate(stress_df.itertuples(index=False), start=end_r + 4):
            for ci, val in enumerate(row, start=1):
                c = ws_risk.cell(row=ri, column=ci, value=sanitize_excel_cell(val))
                if str(stress_df.columns[ci - 1]) == "estimated_pnl_impact_usd":
                    c.number_format = "$#,##0.00"

    # 11. Strategy Backtesting
    _write_df_sheet(
        wb.create_sheet("Strategy Backtesting"),
        "Historical Strategy Backtesting Comparison",
        src_note,
        backtest_summary_df,
        currency_cols={"initial_capital", "final_value", "total_fees", "total_slippage_usd"},
        pct_cols={"gross_return", "net_return", "benchmark_return", "max_drawdown", "win_rate"},
    )
    # 12. Market Anomalies
    _write_df_sheet(
        wb.create_sheet("Market Anomalies"),
        "Market Anomaly & Data Quality Events",
        src_note,
        anomalies_df,
    )
    # 13. Methodology
    meth_df = pd.DataFrame(
        [
            ("Spread", "Best Ask - Best Bid"),
            ("Mid-Price", "(Best Ask + Best Bid) / 2"),
            ("Spread (bps)", "(Best Ask - Best Bid) / Mid-Price * 10,000"),
            ("Order Book Imbalance", "(Bid Volume - Ask Volume) / (Bid Volume + Ask Volume)"),
            ("Average Execution Price", "Sum(Fill Price * Fill Qty) / Sum(Fill Qty)"),
            ("Buy Slippage (bps)", "(Avg Exec Price - Benchmark) / Benchmark * 10,000"),
            ("Sell Slippage (bps)", "(Benchmark - Avg Exec Price) / Benchmark * 10,000"),
            ("Backtest Execution Timing", "Signal at bar t close executes at bar t+1 open (zero look-ahead)"),
            ("TCA Benchmark Join", "Backward-only merge_asof (only quotes at or before submission timestamp)"),
            ("Risk Annualization", "24/7 crypto market (365 days/year)"),
            ("Formula Injection Safety", "Leading =, +, -, @ characters escaped with single quote"),
        ],
        columns=["Metric / Rule", "Formula / Implementation"],
    )
    _write_df_sheet(wb.create_sheet("Methodology"), "Quantitative Methodology & Disclaimers", src_note, meth_df)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out))
    return out
