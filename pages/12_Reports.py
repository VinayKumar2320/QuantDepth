"""Page 12: Reports & Exports (Excel, PDF, CSV, JSON)."""

import json
from datetime import UTC, datetime

import pandas as pd
import streamlit as st
from src.analytics import compute_cross_exchange_deviations
from src.anomalies import detect_anomalies, events_to_df
from src.backtesting import run_backtest
from src.execution import compare_exchange_execution, simulate_order_execution
from src.ingestion import generate_demo_anomaly_scenarios, generate_demo_tca_datasets
from src.liquidity import build_depth_curve_df, compare_liquidity
from src.reporting import generate_excel_report, generate_pdf_report
from src.risk import calculate_risk_metrics, run_stress_tests
from src.utils import resolve_safe_path
from src.utils.ui import apply_terminal_layout, get_services, get_session_export_dir

st.set_page_config(page_title="Reports & Exports | CryptoQuant", page_icon="📄", layout="wide")
ctx = apply_terminal_layout(
    "Reports & Exports",
    "Generate institutional 13-sheet Excel workbooks, PDF research reports, CSV & JSON exports",
)
market_svc, _ = get_services()

st.markdown("Click below to assemble a reproducible snapshot from the active data mode and engines.")
if st.button("📦 Generate Full Research Package (Excel + PDF + JSON)", type="primary"):
    with st.spinner("Building reports from live/demo analytical engines..."):
        quotes, _ = market_svc.fetch_quotes(ctx["symbol"], ctx["exchanges"], mode=ctx["mode"])
        books, _ = market_svc.fetch_order_books(ctx["symbol"], ctx["exchanges"], limit=40, mode=ctx["mode"])
        ov_df = compute_cross_exchange_deviations(quotes)
        liq_df = compare_liquidity(books)
        ex_comp = compare_exchange_execution(books, "buy", 5.0 if "BTC" in ctx["symbol"] else 25.0)
        first_ex = next(iter(books.keys()))
        ob_curve = build_depth_curve_df(books[first_ex])
        sim_res = simulate_order_execution(books[first_ex], "buy", requested_quantity=5.0, fee_rate=ctx["taker_fee_rate"])
        sim_df = pd.DataFrame([{k: (float(v) if hasattr(v, "as_tuple") else v) for k, v in sim_res.model_dump(mode="json").items() if k not in ("fills", "notes")}])
        fills_df = pd.DataFrame([f.model_dump(mode="json") for f in sim_res.fills])

        o_tca, e_tca, q_tca = generate_demo_tca_datasets()
        from src.tca import analyze_tca
        tca_res = analyze_tca(o_tca, e_tca, q_tca)

        p_sum = st.session_state["portfolio_ledger"].summarize()
        candles, _, _ = market_svc.fetch_candles(ctx["symbol"], first_ex, ctx["interval"], 400, ctx["mode"])
        risk = calculate_risk_metrics(candles["close"].pct_change().dropna(), interval=ctx["interval"]) if not candles.empty else {}
        stress = run_stress_tests(p_sum["positions_df"])
        bt_df = pd.DataFrame([run_backtest(candles, s, interval=ctx["interval"], fee_rate=ctx["taker_fee_rate"])["metrics"] for s in ("ma_crossover", "mean_reversion", "momentum", "buy_and_hold")]) if not candles.empty else pd.DataFrame()
        anoms = events_to_df(detect_anomalies(generate_demo_anomaly_scenarios()["isolated_exchange_spike"]))

        ts = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        export_dir = get_session_export_dir()
        xlsx_path = resolve_safe_path(export_dir, f"CryptoQuant_Workbook_{ts}.xlsx")
        pdf_path = resolve_safe_path(export_dir, f"CryptoQuant_Research_Report_{ts}.pdf")

        generate_excel_report(
            xlsx_path, ctx["mode"], ov_df, ex_comp, ob_curve, liq_df,
            sim_df, fills_df, tca_res["orders"], p_sum["positions_df"], risk, stress, bt_df, anoms,
        )
        generate_pdf_report(
            pdf_path, "CryptoQuant Quantitative Research Report", ctx["mode"],
            liq_df, ex_comp, p_sum, risk, bt_df, tca_res["summary"], anoms,
        )
        json_payload = json.dumps(
            {
                "generated_at": ts,
                "mode": ctx["mode"],
                "symbol": ctx["symbol"],
                "liquidity": liq_df.to_dict(orient="records"),
                "execution_comparison": ex_comp.to_dict(orient="records"),
                "portfolio_total_pnl": p_sum["total_pnl_usd"],
                "tca_summary": tca_res["summary"],
            },
            indent=2,
            default=str,
        )
        st.session_state["last_reports"] = {
            "xlsx": xlsx_path,
            "pdf": pdf_path,
            "json": json_payload,
            "liq_csv": liq_df.to_csv(index=False),
            "ts": ts,
        }
        st.success("Generated session-isolated Excel workbook, PDF report, CSV, and JSON package!")

if "last_reports" in st.session_state:
    lr = st.session_state["last_reports"]
    c1, c2, c3, c4 = st.columns(4)
    c1.download_button("⬇ Excel Workbook (.xlsx)", lr["xlsx"].read_bytes(), lr["xlsx"].name, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True)
    c2.download_button("⬇ PDF Report (.pdf)", lr["pdf"].read_bytes(), lr["pdf"].name, "application/pdf", use_container_width=True)
    c3.download_button("⬇ Liquidity CSV", lr["liq_csv"], f"liquidity_{lr['ts']}.csv", "text/csv", use_container_width=True)
    c4.download_button("⬇ Snapshot JSON", lr["json"], f"snapshot_{lr['ts']}.json", "application/json", use_container_width=True)
