"""Coinbase Advanced Trade public REST API adapter (read-only)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pandas as pd

from src.exchanges.base import BaseExchangeAdapter, ExchangeAPIError
from src.models import (
    DataSource,
    MarketQuote,
    MarketTrade,
    OrderBook,
    OrderBookLevel,
)
from src.utils import to_decimal, utc_now

_GRANULARITY_MAP = {
    "1m": "ONE_MINUTE",
    "5m": "FIVE_MINUTE",
    "15m": "FIFTEEN_MINUTE",
    "1h": "ONE_HOUR",
    "4h": "SIX_HOUR",  # Coinbase does not offer 4h natively; documented fallback
    "1d": "ONE_DAY",
}

_INTERVAL_SECONDS = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "4h": 21600,
    "1d": 86400,
}


class CoinbaseAdapter(BaseExchangeAdapter):
    exchange_id = "coinbase"
    display_name = "Coinbase Advanced"
    base_url = "https://api.coinbase.com"
    supported_symbols = [
        "BTC/USD",
        "ETH/USD",
        "SOL/USD",
        "XRP/USD",
        "ADA/USD",
        "DOGE/USD",
        "BTC/USDT",
        "ETH/USDT",
        "SOL/USDT",
    ]

    @staticmethod
    def _pair(symbol: str) -> str:
        return symbol.upper().replace("/", "-")

    async def fetch_order_book(
        self, symbol: str, limit: int = 50, client: httpx.AsyncClient | None = None
    ) -> OrderBook:
        norm = self._ensure_supported(symbol)
        data, latency = await self._get_json(
            "/api/v3/brokerage/market/product_book",
            params={"product_id": self._pair(norm), "limit": min(max(limit, 1), 250)},
            client=client,
        )
        book = data.get("pricebook")
        if not book:
            raise ExchangeAPIError(f"Coinbase returned empty pricebook for {norm}")
        bids = [
            OrderBookLevel(price=to_decimal(lvl["price"]), quantity=to_decimal(lvl["size"]), side="bid")
            for lvl in book.get("bids", [])
            if to_decimal(lvl["price"], Decimal("0")) > 0 and to_decimal(lvl["size"], Decimal("0")) > 0
        ]
        asks = [
            OrderBookLevel(price=to_decimal(lvl["price"]), quantity=to_decimal(lvl["size"]), side="ask")
            for lvl in book.get("asks", [])
            if to_decimal(lvl["price"], Decimal("0")) > 0 and to_decimal(lvl["size"], Decimal("0")) > 0
        ]
        ts_str = book.get("time")
        ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00")) if ts_str else utc_now()
        return OrderBook(
            exchange=self.exchange_id,
            symbol=norm,
            bids=bids,
            asks=asks,
            snapshot_timestamp=ts,
            local_receipt_timestamp=utc_now(),
            data_source=DataSource.LIVE,
            latency_ms=round(latency, 2),
        )

    async def fetch_quote(
        self, symbol: str, client: httpx.AsyncClient | None = None
    ) -> MarketQuote:
        ob = await self.fetch_order_book(symbol, limit=5, client=client)
        if not ob.best_bid or not ob.best_ask or not ob.mid_price:
            raise ExchangeAPIError(f"Coinbase missing top-of-book for {symbol}")
        now = utc_now()
        freshness = max(0.0, (now - ob.snapshot_timestamp).total_seconds())
        return MarketQuote(
            exchange=self.exchange_id,
            symbol=ob.symbol,
            best_bid=ob.best_bid,
            best_ask=ob.best_ask,
            mid_price=ob.mid_price,
            last_price=ob.mid_price,
            exchange_timestamp=ob.snapshot_timestamp,
            local_receipt_timestamp=now,
            latency_ms=ob.latency_ms,
            data_source=DataSource.LIVE,
            freshness_seconds=round(freshness, 3),
            is_stale=freshness > 30.0,
        )

    async def fetch_trades(
        self, symbol: str, limit: int = 50, client: httpx.AsyncClient | None = None
    ) -> list[MarketTrade]:
        norm = self._ensure_supported(symbol)
        data, _ = await self._get_json(
            f"/api/v3/brokerage/market/products/{self._pair(norm)}/ticker",
            params={"limit": min(max(limit, 1), 100)},
            client=client,
        )
        trades: list[MarketTrade] = []
        for t in data.get("trades", []):
            ts_str = t.get("time")
            ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00")) if ts_str else utc_now()
            side_raw = str(t.get("side", "")).lower()
            side = "buy" if side_raw == "buy" else ("sell" if side_raw == "sell" else "unknown")
            price = to_decimal(t.get("price"), Decimal("0"))
            qty = to_decimal(t.get("size"), Decimal("0"))
            if price > 0 and qty > 0:
                trades.append(
                    MarketTrade(
                        trade_id=str(t.get("trade_id", f"{ts.timestamp()}")),
                        exchange=self.exchange_id,
                        symbol=norm,
                        price=price,
                        quantity=qty,
                        side=side,
                        timestamp=ts,
                        data_source=DataSource.LIVE,
                    )
                )
        return trades

    async def fetch_candles(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 200,
        client: httpx.AsyncClient | None = None,
    ) -> pd.DataFrame:
        norm = self._ensure_supported(symbol)
        gran = _GRANULARITY_MAP.get(interval, "ONE_HOUR")
        step = _INTERVAL_SECONDS.get(interval, 3600)
        end_ts = int(datetime.now(UTC).timestamp())
        start_ts = end_ts - step * min(max(limit, 10), 300)
        data, _ = await self._get_json(
            f"/api/v3/brokerage/market/products/{self._pair(norm)}/candles",
            params={"start": str(start_ts), "end": str(end_ts), "granularity": gran},
            client=client,
        )
        rows = []
        for c in data.get("candles", []):
            rows.append(
                {
                    "timestamp": datetime.fromtimestamp(int(c["start"]), tz=UTC),
                    "open": float(c["open"]),
                    "high": float(c["high"]),
                    "low": float(c["low"]),
                    "close": float(c["close"]),
                    "volume": float(c["volume"]),
                }
            )
        df = pd.DataFrame(rows)
        if not df.empty:
            df = df.sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True)
        return df
