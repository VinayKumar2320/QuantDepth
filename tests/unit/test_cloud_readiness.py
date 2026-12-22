"""Cloud readiness, bounded caching, session isolation, and missing-directory tests."""

from __future__ import annotations

from pathlib import Path

from src.ingestion import MarketDataService
from src.storage import DatabaseManager


def test_bounded_ttl_cache_eviction():
    svc = MarketDataService(max_cache_entries=3)
    svc._cache_set("a", 1, ttl=60)
    svc._cache_set("b", 2, ttl=60)
    svc._cache_set("c", 3, ttl=60)
    svc._cache_set("d", 4, ttl=60)
    assert len(svc._cache) <= 3
    assert svc._cache_get("d") == 4


def test_database_auto_creates_missing_parent_dir(tmp_path: Path):
    nested_db = tmp_path / "deep" / "session_dir" / "cryptoquant.db"
    assert not nested_db.parent.exists()
    db = DatabaseManager(db_path=nested_db)
    db.seed_reference_data()
    assert nested_db.exists()
    counts = db.get_table_counts()
    assert counts["exchanges"] >= 4


def test_separate_session_databases_are_isolated(tmp_path: Path):
    db_a = DatabaseManager(db_path=tmp_path / "sess_a" / "cryptoquant.db")
    db_b = DatabaseManager(db_path=tmp_path / "sess_b" / "cryptoquant.db")
    db_a.log_health("ui", "INFO", "session-a-only-marker")
    rows_b = db_b.query_all("SELECT message FROM system_health_logs")
    assert len(rows_b) == 0


def test_offline_mode_independent_of_network():
    svc = MarketDataService()
    quotes, errs = svc.fetch_quotes("BTC/USD", mode="offline")
    assert len(quotes) == 3
    assert errs == {}
    books, b_errs = svc.fetch_order_books("ETH/USD", limit=15, mode="offline")
    assert len(books) == 3
    assert b_errs == {}
