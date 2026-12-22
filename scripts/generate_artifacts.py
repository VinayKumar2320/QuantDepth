"""Generate reproducible sample CSVs, Excel workbook, PDF report, and SQLite seed."""

from __future__ import annotations

import pandas as pd

from src.analytics import compute_cross_exchange_deviations
from src.anomalies import detect_anomalies, events_to_df
from src.backtesting import run_backtest
from src.config import settings
from src.execution import compare_exchange_execution, simulate_order_execution
from src.ingestion import (
    MarketDataService,
    generate_demo_anomaly_scenarios,
    generate_demo_portfolio,
    generate_demo_tca_datasets,
    save_sample_datasets,
)
from src.liquidity import build_depth_curve_df, compare_liquidity
from src.portfolio import PortfolioLedger
from src.reporting import generate_excel_report, generate_pdf_report
from src.risk import calculate_risk_metrics, run_stress_tests
from src.storage import DatabaseManager
from src.tca import analyze_tca


def main() -> None:
    paths = save_sample_datasets(settings.sample_dir)
    print("Saved sample CSVs:", {k: str(v) for k, v in paths.items()})

    svc = MarketDataService()
    db = DatabaseManager()
    db.seed_reference_data()

    quotes, _ = svc.fetch_quotes("BTC/USD", mode="offline")
    books, _ = svc.fetch_order_books("BTC/USD", limit=40, mode="offline")
    candles, _, _ = svc.fetch_candles("BTC/USD", "demo_alpha", "1h", 500, mode="offline")
    db.save_candles("demo_alpha", "BTC/USD", "1h", candles, "synthetic")

    for q in quotes.values():
        db.save_quote(q.model_dump(mode="json"))

    ov_df = compute_cross_exchange_deviations(quotes)
    liq_df = compare_liquidity(books)
    ex_comp = compare_exchange_execution(books, "buy", 5.0)
    ob_curve = build_depth_curve_df(books["demo_alpha"])
    sim_res = simulate_order_execution(books["demo_alpha"], "buy", requested_quantity=5.0)
    db.save_execution_result(sim_res.model_dump(mode="json"))

    sim_df = pd.DataFrame([{k: (float(v) if hasattr(v, "as_tuple") else v) for k, v in sim_res.model_dump(mode="json").items() if k not in ("fills", "notes")}])
    fills_df = pd.DataFrame([f.model_dump(mode="json") for f in sim_res.fills])

    o_tca, e_tca, q_tca = generate_demo_tca_datasets()
    tca_res = analyze_tca(o_tca, e_tca, q_tca)
    p_sum = PortfolioLedger(generate_demo_portfolio()).summarize()
    risk = calculate_risk_metrics(candles["close"].pct_change().dropna(), interval="1h")
    stress = run_stress_tests(p_sum["positions_df"])
    bt_rows = [run_backtest(candles, s, interval="1h")["metrics"] for s in ("ma_crossover", "mean_reversion", "momentum", "buy_and_hold")]
    bt_df = pd.DataFrame(bt_rows)
    anoms = events_to_df(detect_anomalies(generate_demo_anomaly_scenarios()["isolated_exchange_spike"]))

    settings.export_dir.mkdir(parents=True, exist_ok=True)
    xlsx_path = settings.export_dir / "CryptoQuant_Demo_Workbook.xlsx"
    pdf_path = settings.export_dir / "CryptoQuant_Demo_Research_Report.pdf"

    generate_excel_report(
        xlsx_path, "offline", ov_df, ex_comp, ob_curve, liq_df,
        sim_df, fills_df, tca_res["orders"], p_sum["positions_df"], risk, stress, bt_df, anoms,
    )
    generate_pdf_report(
        pdf_path, "CryptoQuant Quantitative Research Report (Demo Snapshot)", "offline",
        liq_df, ex_comp, p_sum, risk, bt_df, tca_res["summary"], anoms,
    )
    print(f"Generated Excel: {xlsx_path}")
    print(f"Generated PDF:   {pdf_path}")


if __name__ == "__main__":
    main()
