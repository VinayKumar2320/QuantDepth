"""SQLite persistence layer using safe parameterized SQL."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from src.config import settings
from src.utils import get_logger

logger = get_logger("cryptoquant.storage")

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS exchanges (
    exchange_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    maker_fee REAL NOT NULL,
    taker_fee REAL NOT NULL,
    is_live INTEGER NOT NULL DEFAULT 1,
    api_base_url TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS assets (
    symbol TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT DEFAULT 'crypto'
);

CREATE TABLE IF NOT EXISTS trading_pairs (
    pair_id INTEGER PRIMARY KEY AUTOINCREMENT,
    exchange_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    base_asset TEXT NOT NULL,
    quote_currency TEXT NOT NULL,
    UNIQUE(exchange_id, symbol),
    FOREIGN KEY (exchange_id) REFERENCES exchanges(exchange_id)
);

CREATE TABLE IF NOT EXISTS market_quotes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    exchange_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    best_bid REAL NOT NULL,
    best_ask REAL NOT NULL,
    mid_price REAL NOT NULL,
    spread_bps REAL NOT NULL,
    last_price REAL,
    volume_24h REAL,
    exchange_ts TEXT NOT NULL,
    receipt_ts TEXT NOT NULL,
    latency_ms REAL,
    data_source TEXT NOT NULL,
    UNIQUE(exchange_id, symbol, exchange_ts, data_source)
);
CREATE INDEX IF NOT EXISTS idx_quotes_exch_sym_ts ON market_quotes(exchange_id, symbol, exchange_ts);

CREATE TABLE IF NOT EXISTS order_book_snapshots (
    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    exchange_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    best_bid REAL,
    best_ask REAL,
    mid_price REAL,
    spread_bps REAL,
    depth_5bps_usd REAL,
    depth_10bps_usd REAL,
    depth_25bps_usd REAL,
    depth_50bps_usd REAL,
    depth_100bps_usd REAL,
    imbalance_10bps REAL,
    quality_status TEXT NOT NULL,
    data_source TEXT NOT NULL,
    snapshot_ts TEXT NOT NULL,
    UNIQUE(exchange_id, symbol, snapshot_ts, data_source)
);
CREATE INDEX IF NOT EXISTS idx_ob_snap_exch_sym_ts ON order_book_snapshots(exchange_id, symbol, snapshot_ts);

CREATE TABLE IF NOT EXISTS order_book_levels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('bid', 'ask')),
    price REAL NOT NULL,
    quantity REAL NOT NULL,
    notional REAL NOT NULL,
    FOREIGN KEY (snapshot_id) REFERENCES order_book_snapshots(snapshot_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_ob_levels_snap ON order_book_levels(snapshot_id);

CREATE TABLE IF NOT EXISTS historical_candles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    exchange_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    interval TEXT NOT NULL,
    ts TEXT NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume REAL NOT NULL,
    data_source TEXT NOT NULL,
    UNIQUE(exchange_id, symbol, interval, ts, data_source)
);
CREATE INDEX IF NOT EXISTS idx_candles_lookup ON historical_candles(exchange_id, symbol, interval, ts);

CREATE TABLE IF NOT EXISTS market_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_id TEXT NOT NULL,
    exchange_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    price REAL NOT NULL,
    quantity REAL NOT NULL,
    side TEXT,
    ts TEXT NOT NULL,
    data_source TEXT NOT NULL,
    UNIQUE(exchange_id, symbol, trade_id)
);
CREATE INDEX IF NOT EXISTS idx_trades_exch_sym_ts ON market_trades(exchange_id, symbol, ts);

CREATE TABLE IF NOT EXISTS simulated_orders (
    order_id TEXT PRIMARY KEY,
    exchange_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    order_type TEXT NOT NULL CHECK (order_type IN ('market', 'limit')),
    requested_quantity REAL NOT NULL,
    executed_quantity REAL NOT NULL,
    unfilled_quantity REAL NOT NULL,
    fill_rate REAL NOT NULL,
    avg_execution_price REAL,
    benchmark_price REAL,
    gross_notional REAL NOT NULL,
    fees REAL NOT NULL,
    slippage_bps REAL NOT NULL,
    total_cost REAL NOT NULL,
    data_source TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS execution_fills (
    fill_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    exchange_id TEXT NOT NULL,
    price REAL NOT NULL,
    quantity REAL NOT NULL,
    notional REAL NOT NULL,
    fee REAL NOT NULL,
    level_index INTEGER NOT NULL,
    filled_at TEXT NOT NULL,
    FOREIGN KEY (order_id) REFERENCES simulated_orders(order_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS portfolio_positions (
    position_id TEXT PRIMARY KEY,
    asset TEXT NOT NULL,
    exchange_id TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('long', 'short')),
    quantity REAL NOT NULL,
    avg_entry_price REAL NOT NULL,
    realized_pnl REAL NOT NULL DEFAULT 0,
    fees_paid REAL NOT NULL DEFAULT 0,
    quote_currency TEXT NOT NULL DEFAULT 'USD',
    is_simulated INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS portfolio_transactions (
    tx_id TEXT PRIMARY KEY,
    position_id TEXT,
    asset TEXT NOT NULL,
    exchange_id TEXT NOT NULL,
    side TEXT NOT NULL,
    quantity REAL NOT NULL,
    price REAL NOT NULL,
    fee REAL NOT NULL DEFAULT 0,
    realized_pnl REAL NOT NULL DEFAULT 0,
    tx_ts TEXT NOT NULL,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS backtest_runs (
    run_id TEXT PRIMARY KEY,
    strategy TEXT NOT NULL,
    exchange_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    interval TEXT NOT NULL,
    initial_capital REAL NOT NULL,
    final_value REAL NOT NULL,
    gross_return REAL NOT NULL,
    net_return REAL NOT NULL,
    sharpe_ratio REAL,
    max_drawdown REAL,
    num_trades INTEGER NOT NULL,
    total_fees REAL NOT NULL,
    parameters_json TEXT NOT NULL,
    data_source TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS backtest_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    entry_ts TEXT NOT NULL,
    exit_ts TEXT,
    side TEXT NOT NULL,
    quantity REAL NOT NULL,
    entry_price REAL NOT NULL,
    exit_price REAL,
    fees REAL NOT NULL,
    pnl REAL,
    FOREIGN KEY (run_id) REFERENCES backtest_runs(run_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS anomaly_events (
    event_id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    exchange_id TEXT NOT NULL,
    asset TEXT NOT NULL,
    anomaly_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    classification TEXT NOT NULL,
    metric_value REAL,
    threshold_value REAL,
    evidence TEXT NOT NULL,
    details_json TEXT,
    data_source TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_anomaly_ts ON anomaly_events(ts);

CREATE TABLE IF NOT EXISTS system_health_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    component TEXT NOT NULL,
    exchange_id TEXT,
    level TEXT NOT NULL,
    latency_ms REAL,
    message TEXT NOT NULL
);
"""


class DatabaseManager:
    """Thread-safe SQLite manager with parameterized queries and schema bootstrapping."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path else settings.database_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.initialize()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        with self._lock, self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self._lock, self.connect() as conn:
            cur = conn.execute(sql, params)
            return cur.lastrowid or cur.rowcount

    def executemany(self, sql: str, rows: list[tuple[Any, ...]]) -> int:
        if not rows:
            return 0
        with self._lock, self.connect() as conn:
            cur = conn.executemany(sql, rows)
            return cur.rowcount

    def query_df(self, sql: str, params: tuple[Any, ...] = ()) -> pd.DataFrame:
        with self._lock, self.connect() as conn:
            return pd.read_sql_query(sql, conn, params=params)

    def query_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._lock, self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def get_table_counts(self) -> dict[str, int]:
        tables = [
            "exchanges",
            "market_quotes",
            "order_book_snapshots",
            "historical_candles",
            "market_trades",
            "simulated_orders",
            "portfolio_positions",
            "backtest_runs",
            "anomaly_events",
            "system_health_logs",
        ]
        counts: dict[str, int] = {}
        with self._lock, self.connect() as conn:
            for t in tables:
                row = conn.execute(f"SELECT COUNT(*) AS cnt FROM {t}").fetchone()
                counts[t] = int(row["cnt"]) if row else 0
        return counts

    def get_db_size_bytes(self) -> int:
        return self.db_path.stat().st_size if self.db_path.exists() else 0

    def seed_reference_data(self) -> None:
        now = datetime.now(UTC).isoformat()
        exchanges = [
            ("coinbase", "Coinbase Advanced", 0.0040, 0.0060, 1, "https://api.coinbase.com", now),
            ("kraken", "Kraken", 0.0025, 0.0040, 1, "https://api.kraken.com", now),
            ("bitstamp", "Bitstamp", 0.0030, 0.0040, 1, "https://www.bitstamp.net", now),
            ("binance_us", "Binance.US", 0.0000, 0.0010, 1, "https://api.binance.us", now),
            ("demo_alpha", "Demo Alpha Venue (Synthetic)", 0.0008, 0.0010, 0, None, now),
            ("demo_beta", "Demo Beta Venue (Synthetic)", 0.0010, 0.0015, 0, None, now),
            ("demo_gamma", "Demo Gamma Venue (Synthetic)", 0.0005, 0.0020, 0, None, now),
        ]
        self.executemany(
            """
            INSERT OR REPLACE INTO exchanges
            (exchange_id, display_name, maker_fee, taker_fee, is_live, api_base_url, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            exchanges,
        )
        assets = [
            ("BTC", "Bitcoin", "layer1"),
            ("ETH", "Ethereum", "layer1"),
            ("SOL", "Solana", "layer1"),
            ("XRP", "XRP", "payments"),
            ("ADA", "Cardano", "layer1"),
            ("DOGE", "Dogecoin", "meme"),
        ]
        self.executemany(
            "INSERT OR IGNORE INTO assets (symbol, name, category) VALUES (?, ?, ?)",
            assets,
        )

    def save_quote(self, quote_dict: dict[str, Any]) -> None:
        bid = float(quote_dict["best_bid"])
        ask = float(quote_dict["best_ask"])
        mid = float(quote_dict["mid_price"])
        spread_bps = ((ask - bid) / mid * 10000.0) if mid > 0 else 0.0
        self.execute(
            """
            INSERT OR IGNORE INTO market_quotes
            (exchange_id, symbol, best_bid, best_ask, mid_price, spread_bps,
             last_price, volume_24h, exchange_ts, receipt_ts, latency_ms, data_source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                quote_dict["exchange"],
                quote_dict["symbol"],
                bid,
                ask,
                mid,
                spread_bps,
                float(quote_dict["last_price"]) if quote_dict.get("last_price") is not None else None,
                float(quote_dict["volume_24h"]) if quote_dict.get("volume_24h") is not None else None,
                str(quote_dict["exchange_timestamp"]),
                str(quote_dict["local_receipt_timestamp"]),
                quote_dict.get("latency_ms"),
                str(quote_dict.get("data_source", "live")),
            ),
        )

    def save_orderbook_snapshot(
        self,
        exchange: str,
        symbol: str,
        snapshot_ts: str,
        metrics: dict[str, Any],
        bids: list[tuple[float, float]],
        asks: list[tuple[float, float]],
        quality_status: str = "ok",
        data_source: str = "live",
    ) -> int:
        with self._lock, self.connect() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO order_book_snapshots
                (exchange_id, symbol, best_bid, best_ask, mid_price, spread_bps,
                 depth_5bps_usd, depth_10bps_usd, depth_25bps_usd, depth_50bps_usd,
                 depth_100bps_usd, imbalance_10bps, quality_status, data_source, snapshot_ts)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    exchange,
                    symbol,
                    metrics.get("best_bid"),
                    metrics.get("best_ask"),
                    metrics.get("mid_price"),
                    metrics.get("spread_bps"),
                    metrics.get("depth_5bps_usd"),
                    metrics.get("depth_10bps_usd"),
                    metrics.get("depth_25bps_usd"),
                    metrics.get("depth_50bps_usd"),
                    metrics.get("depth_100bps_usd"),
                    metrics.get("imbalance_10bps"),
                    quality_status,
                    data_source,
                    snapshot_ts,
                ),
            )
            if cur.rowcount == 0:
                return 0
            snap_id = int(cur.lastrowid)
            level_rows = [(snap_id, "bid", p, q, p * q) for p, q in bids[:40]] + [
                (snap_id, "ask", p, q, p * q) for p, q in asks[:40]
            ]
            conn.executemany(
                """
                INSERT INTO order_book_levels (snapshot_id, side, price, quantity, notional)
                VALUES (?, ?, ?, ?, ?)
                """,
                level_rows,
            )
            return snap_id

    def save_candles(
        self, exchange: str, symbol: str, interval: str, df: pd.DataFrame, data_source: str = "live"
    ) -> int:
        if df.empty:
            return 0
        rows = [
            (
                exchange,
                symbol,
                interval,
                pd.Timestamp(r.timestamp).isoformat(),
                float(r.open),
                float(r.high),
                float(r.low),
                float(r.close),
                float(r.volume),
                data_source,
            )
            for r in df.itertuples(index=False)
        ]
        return self.executemany(
            """
            INSERT OR IGNORE INTO historical_candles
            (exchange_id, symbol, interval, ts, open, high, low, close, volume, data_source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )

    def save_execution_result(self, result_dict: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO simulated_orders
                (order_id, exchange_id, symbol, side, order_type, requested_quantity,
                 executed_quantity, unfilled_quantity, fill_rate, avg_execution_price,
                 benchmark_price, gross_notional, fees, slippage_bps, total_cost,
                 data_source, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    result_dict["order_id"],
                    result_dict["exchange"],
                    result_dict["symbol"],
                    str(result_dict["side"]),
                    str(result_dict["order_type"]),
                    float(result_dict["requested_quantity"]),
                    float(result_dict["executed_quantity"]),
                    float(result_dict["unfilled_quantity"]),
                    float(result_dict["fill_rate"]),
                    float(result_dict["average_execution_price"])
                    if result_dict.get("average_execution_price") is not None
                    else None,
                    float(result_dict["benchmark_price"])
                    if result_dict.get("benchmark_price") is not None
                    else None,
                    float(result_dict["gross_notional"]),
                    float(result_dict["fees"]),
                    float(result_dict["slippage_bps"]),
                    float(result_dict["total_cost"]),
                    str(result_dict.get("data_source", "synthetic")),
                    now,
                ),
            )
            for f in result_dict.get("fills", []):
                conn.execute(
                    """
                    INSERT OR REPLACE INTO execution_fills
                    (fill_id, order_id, exchange_id, price, quantity, notional, fee, level_index, filled_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f["fill_id"],
                        result_dict["order_id"],
                        f["exchange"],
                        float(f["price"]),
                        float(f["quantity"]),
                        float(f["notional"]),
                        float(f["fee"]),
                        int(f["level_index"]),
                        str(f.get("timestamp", now)),
                    ),
                )

    def save_backtest_run(
        self,
        run_id: str,
        strategy: str,
        exchange: str,
        symbol: str,
        interval: str,
        metrics: dict[str, Any],
        parameters: dict[str, Any],
        data_source: str = "synthetic",
    ) -> None:
        now = datetime.now(UTC).isoformat()
        self.execute(
            """
            INSERT OR REPLACE INTO backtest_runs
            (run_id, strategy, exchange_id, symbol, interval, initial_capital,
             final_value, gross_return, net_return, sharpe_ratio, max_drawdown,
             num_trades, total_fees, parameters_json, data_source, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                strategy,
                exchange,
                symbol,
                interval,
                float(metrics.get("initial_capital", 0)),
                float(metrics.get("final_value", 0)),
                float(metrics.get("gross_return", 0)),
                float(metrics.get("net_return", 0)),
                float(metrics["sharpe_ratio"]) if metrics.get("sharpe_ratio") is not None else None,
                float(metrics["max_drawdown"]) if metrics.get("max_drawdown") is not None else None,
                int(metrics.get("num_trades", 0)),
                float(metrics.get("total_fees", 0)),
                json.dumps(parameters),
                data_source,
                now,
            ),
        )

    def log_health(
        self,
        component: str,
        level: str,
        message: str,
        exchange_id: str | None = None,
        latency_ms: float | None = None,
    ) -> None:
        self.execute(
            """
            INSERT INTO system_health_logs (ts, component, exchange_id, level, latency_ms, message)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (datetime.now(UTC).isoformat(), component, exchange_id, level, latency_ms, message),
        )
