"""Reusable analytical SQL queries for SQLite reporting and interview demonstration."""

SQL_ANALYTICS_QUERIES: dict[str, dict[str, str]] = {
    "daily_volume_by_exchange": {
        "description": "Daily trading volume aggregated by exchange and symbol from historical candles.",
        "sql": """
SELECT
    substr(ts, 1, 10) AS trade_date,
    exchange_id,
    symbol,
    SUM(volume) AS base_volume,
    SUM(volume * close) AS est_quote_volume_usd,
    COUNT(*) AS num_bars
FROM historical_candles
GROUP BY substr(ts, 1, 10), exchange_id, symbol
ORDER BY trade_date DESC, est_quote_volume_usd DESC;
""".strip(),
    },
    "vwap_by_asset": {
        "description": "Volume-Weighted Average Price (VWAP) computed from candle bars or trades.",
        "sql": """
SELECT
    symbol,
    exchange_id,
    SUM(close * volume) / NULLIF(SUM(volume), 0) AS vwap,
    SUM(volume) AS total_volume
FROM historical_candles
GROUP BY symbol, exchange_id
ORDER BY symbol, exchange_id;
""".strip(),
    },
    "avg_spread_by_exchange": {
        "description": "Average, min, and max bid-ask spread in basis points per exchange.",
        "sql": """
SELECT
    exchange_id,
    symbol,
    COUNT(*) AS num_observations,
    ROUND(AVG(spread_bps), 3) AS avg_spread_bps,
    ROUND(MIN(spread_bps), 3) AS min_spread_bps,
    ROUND(MAX(spread_bps), 3) AS max_spread_bps
FROM market_quotes
GROUP BY exchange_id, symbol
ORDER BY avg_spread_bps ASC;
""".strip(),
    },
    "net_position_by_asset_exchange": {
        "description": "Net simulated position quantities and realized P&L by asset and exchange.",
        "sql": """
SELECT
    asset,
    exchange_id,
    SUM(CASE WHEN direction = 'long' THEN quantity ELSE -quantity END) AS net_quantity,
    ROUND(SUM(realized_pnl), 2) AS total_realized_pnl,
    ROUND(SUM(fees_paid), 2) AS total_fees_paid
FROM portfolio_positions
GROUP BY asset, exchange_id
ORDER BY asset, exchange_id;
""".strip(),
    },
    "daily_trading_fees": {
        "description": "Daily total simulated execution fees and gross notional traded.",
        "sql": """
SELECT
    substr(created_at, 1, 10) AS trade_date,
    exchange_id,
    COUNT(*) AS num_orders,
    ROUND(SUM(gross_notional), 2) AS gross_notional,
    ROUND(SUM(fees), 2) AS total_fees,
    ROUND(SUM(fees) / NULLIF(SUM(gross_notional), 0) * 10000, 2) AS effective_fee_bps
FROM simulated_orders
GROUP BY substr(created_at, 1, 10), exchange_id
ORDER BY trade_date DESC;
""".strip(),
    },
    "avg_execution_slippage": {
        "description": "Average adverse slippage in bps and fill rate by exchange and side.",
        "sql": """
SELECT
    exchange_id,
    side,
    COUNT(*) AS num_orders,
    ROUND(AVG(slippage_bps), 2) AS avg_slippage_bps,
    ROUND(AVG(fill_rate) * 100, 2) AS avg_fill_rate_pct
FROM simulated_orders
GROUP BY exchange_id, side
ORDER BY avg_slippage_bps ASC;
""".strip(),
    },
    "partial_fill_frequency": {
        "description": "Frequency and average unfilled ratio of partially filled simulated orders.",
        "sql": """
SELECT
    exchange_id,
    symbol,
    COUNT(*) AS total_orders,
    SUM(CASE WHEN unfilled_quantity > 0 THEN 1 ELSE 0 END) AS partial_fills,
    ROUND(100.0 * SUM(CASE WHEN unfilled_quantity > 0 THEN 1 ELSE 0 END) / COUNT(*), 2) AS partial_fill_pct
FROM simulated_orders
GROUP BY exchange_id, symbol;
""".strip(),
    },
    "anomaly_frequency": {
        "description": "Detected anomaly counts grouped by classification and severity.",
        "sql": """
SELECT
    classification,
    severity,
    COUNT(*) AS event_count
FROM anomaly_events
GROUP BY classification, severity
ORDER BY event_count DESC;
""".strip(),
    },
    "strategy_comparison": {
        "description": "Comparison of recorded historical backtest runs ordered by net return.",
        "sql": """
SELECT
    strategy,
    symbol,
    exchange_id,
    ROUND(net_return * 100, 2) AS net_return_pct,
    ROUND(sharpe_ratio, 3) AS sharpe_ratio,
    ROUND(max_drawdown * 100, 2) AS max_drawdown_pct,
    num_trades,
    ROUND(total_fees, 2) AS total_fees
FROM backtest_runs
ORDER BY net_return DESC;
""".strip(),
    },
}
