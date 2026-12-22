"""Integration tests for FastAPI endpoints, SQLite storage, Parquet, and Excel/PDF exports."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from src.api.main import app
from src.ingestion import (
    generate_demo_candles,
    generate_demo_order_book,
    generate_demo_portfolio,
    generate_demo_quote,
    generate_demo_tca_datasets,
)
from src.liquidity import analyze_order_book, compare_liquidity
from src.portfolio import PortfolioLedger
from src.reporting import generate_excel_report, generate_pdf_report
from src.storage import SQL_ANALYTICS_QUERIES, DatabaseManager, ParquetStore
from src.tca import analyze_tca

client = TestClient(app)


class TestFastAPIEndpoints:
    def test_health_and_metadata(self):
        r = client.get("/api/v1/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        assert client.get("/api/v1/exchanges?mode=offline").status_code == 200
        assert client.get("/api/v1/markets").status_code == 200
        assert client.get("/api/v1/market/overview?symbol=BTC/USD&mode=offline").status_code == 200
        assert client.get("/api/v1/market/orderbook?symbol=BTC/USD&exchange=demo_alpha&mode=offline").status_code == 200
        assert client.get("/api/v1/market/history?symbol=BTC/USD&exchange=demo_alpha&mode=offline").status_code == 200
        assert client.get("/api/v1/liquidity/metrics?symbol=BTC/USD&exchange=demo_alpha&mode=offline").status_code == 200
        assert client.get("/api/v1/liquidity/compare?symbol=BTC/USD&mode=offline").status_code == 200

    def test_post_analytics_endpoints(self):
        r_sim = client.post("/api/v1/execution/simulate", json={"symbol": "BTC/USD", "exchange": "demo_alpha", "side": "buy", "requested_quantity": 3.0, "mode": "offline"})
        assert r_sim.status_code == 200
        assert float(r_sim.json()["executed_quantity"]) == 3.0

        assert client.post("/api/v1/execution/compare", json={"symbol": "BTC/USD", "side": "buy", "requested_quantity": 3.0, "mode": "offline"}).status_code == 200
        assert client.post("/api/v1/execution/route", json={"symbol": "BTC/USD", "side": "buy", "requested_quantity": 8.0, "mode": "offline"}).status_code == 200
        assert client.post("/api/v1/tca/analyze").status_code == 200
        assert client.post("/api/v1/portfolio/analyze").status_code == 200
        assert client.post("/api/v1/risk/calculate", json={"symbol": "BTC/USD", "exchange": "demo_alpha", "mode": "offline"}).status_code == 200
        assert client.post("/api/v1/risk/stress-test").status_code == 200
        assert client.post("/api/v1/backtest/run", json={"strategy": "ma_crossover", "mode": "offline"}).status_code == 200
        assert client.post("/api/v1/backtest/compare", json={"mode": "offline"}).status_code == 200
        assert client.post("/api/v1/regimes/analyze", json={"strategy": "ma_crossover", "mode": "offline"}).status_code == 200
        assert client.get("/api/v1/anomalies").status_code == 200
        assert client.post("/api/v1/anomalies/detect", json={"scenario": "isolated_exchange_spike"}).status_code == 200
        assert client.post("/api/v1/reports/generate", json={"format": "json", "mode": "offline"}).status_code == 200


class TestStorageAndSQL:
    def test_sqlite_crud_and_all_analytical_queries(self, tmp_path: Path):
        db = DatabaseManager(tmp_path / "test.db")
        db.seed_reference_data()
        q = generate_demo_quote("demo_alpha", "BTC/USD")
        db.save_quote(q.model_dump(mode="json"))
        ob = generate_demo_order_book("demo_alpha", "BTC/USD", 15)
        snap_id = db.save_orderbook_snapshot(
            ob.exchange, ob.symbol, ob.snapshot_timestamp.isoformat(), analyze_order_book(ob),
            [(float(lvl.price), float(lvl.quantity)) for lvl in ob.bids],
            [(float(lvl.price), float(lvl.quantity)) for lvl in ob.asks],
        )
        assert snap_id > 0
        candles = generate_demo_candles("BTC/USD", num_bars=48)
        inserted = db.save_candles("demo_alpha", "BTC/USD", "1h", candles, "synthetic")
        assert inserted == 48
        # Duplicate prevention check
        assert db.save_candles("demo_alpha", "BTC/USD", "1h", candles, "synthetic") == 0

        for name, meta in SQL_ANALYTICS_QUERIES.items():
            df = db.query_df(meta["sql"])
            assert isinstance(df, pd.DataFrame), f"SQL query failed: {name}"

    def test_parquet_roundtrip(self, tmp_path: Path):
        store = ParquetStore(tmp_path / "pq")
        df = generate_demo_candles("BTC/USD", num_bars=24)
        p = store.write(df, "demo_alpha", "BTC/USD", "1h")
        assert p.exists()
        loaded = store.read("demo_alpha", "BTC/USD", "1h")
        assert loaded is not None and len(loaded) == 24


class TestReportingExports:
    def test_excel_and_pdf_generation(self, tmp_path: Path):
        books = {"demo_alpha": generate_demo_order_book("demo_alpha", "BTC/USD", 15)}
        liq_df = compare_liquidity(books)
        o, e, q = generate_demo_tca_datasets(num_orders=10)
        tca = analyze_tca(o, e, q)
        p_sum = PortfolioLedger(generate_demo_portfolio()).summarize()

        xlsx_path = tmp_path / "report.xlsx"
        generate_excel_report(
            xlsx_path, "offline", liq_df, pd.DataFrame(), pd.DataFrame(), liq_df,
            pd.DataFrame(), pd.DataFrame(), tca["orders"], p_sum["positions_df"],
            {"annualized_volatility": 0.65, "sharpe_ratio": 1.2, "max_drawdown": -0.18},
            pd.DataFrame([{"scenario": "Crash", "estimated_pnl_impact_usd": -50000.0}]),
            pd.DataFrame(), pd.DataFrame([{"note": "=SUM(1,2)"}]),
        )
        assert xlsx_path.exists() and xlsx_path.stat().st_size > 5000
        wb = load_workbook(xlsx_path)
        assert len(wb.sheetnames) == 13
        # Verify formula injection escaped in Market Anomalies sheet
        assert str(wb["Market Anomalies"]["A5"].value).startswith("'")

        pdf_path = tmp_path / "report.pdf"
        generate_pdf_report(
            pdf_path, "Test Report", "offline", liq_df, pd.DataFrame(), p_sum,
            {"annualized_volatility": 0.65, "sharpe_ratio": 1.2, "max_drawdown": -0.18},
            pd.DataFrame(), tca["summary"], pd.DataFrame(),
        )
        assert pdf_path.exists() and pdf_path.stat().st_size > 2000
