"""Bitstamp public v2 REST API adapter (read-only)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pandas as pd

from src.exchanges.base import BaseExchangeAdapter
from src.models import (
    DataSource,
    MarketQuote,
    MarketTrade,
    OrderBook,
    OrderBookLevel,
)
from src.utils import to_decimal, utc_now

_STEP_MAP = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
}


class BitstampAdapter(BaseExchangeAdapter):
    exchange_id = "bitstamp"
    display_name = "Bitstamp"
    base_url = "https://www.bitstamp.net/api/v2"
    supported_symbols = [
        "BTC/USD",
        "ETH/USD",
        "SOL/USD",
        "XRP/USD",
        "ADA/USD",
        "DOGE/USD",
        "BTC/USDT",
        "ETH/USDT",
    ]

    @staticmethod
    def _pair(symbol: str) -> str:
        return symbol.upper().replace("/", "").lower()

    async def fetch_quote(
        self, symbol: str, client: httpx.AsyncClient | None = None
    ) -> MarketQuote:
        norm = self._ensure_supported(symbol)
        data, latency = await self._get_json(f"/ticker/{self._pair(norm)}/", client=client)
        bid = to_decimal(data["bid"])
        ask = to_decimal(data["ask"])
        mid = (bid + ask) / Decimal("2")
        last = to_decimal(data["last"])
        vol = to_decimal(data.get("volume", "0"), Decimal("0"))
        chg = to_decimal(data.get("percent_change_24")) if data.get("percent_change_24") is not None else None
        ex_ts = datetime.fromtimestamp(int(data["timestamp"]), tz=UTC)
        now = utc_now()
        freshness = max(0.0, (now - ex_ts).total_seconds())
        return MarketQuote(
            exchange=self.exchange_id,
            symbol=norm,
            best_bid=bid,
            best_ask=ask,
            mid_price=mid,
            last_price=last,
            volume_24h=vol,
            change_24h_pct=chg,
            exchange_timestamp=ex_ts,
            local_receipt_timestamp=now,
            latency_ms=round(latency, 2),
            data_source=DataSource.LIVE,
            freshness_seconds=round(freshness, 3),
            is_stale=freshness > 30.0,
        )

    async def fetch_order_book(
        self, symbol: str, limit: int = 50, client: httpx.AsyncClient | None = None
    ) -> OrderBook:
        norm = self._ensure_supported(symbol)
        data, latency = await self._get_json(f"/order_book/{self._pair(norm)}/", client=client)
        bids = [
            OrderBookLevel(price=to_decimal(lvl[0]), quantity=to_decimal(lvl[1]), side="bid")
            for lvl in data.get("bids", [])[:limit]
            if to_decimal(lvl[0], Decimal("0")) > 0 and to_decimal(lvl[1], Decimal("0")) > 0
        ]
        asks = [
            OrderBookLevel(price=to_decimal(lvl[0]), quantity=to_decimal(lvl[1]), side="ask")
            for lvl in data.get("asks", [])[:limit]
            if to_decimal(lvl[0], Decimal("0")) > 0 and to_decimal(lvl[1], Decimal("0")) > 0
        ]
        ts = datetime.fromtimestamp(int(data["timestamp"]), tz=UTC)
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

    async def fetch_trades(
        self, symbol: str, limit: int = 50, client: httpx.AsyncClient | None = None
    ) -> list[MarketTrade]:
        norm = self._ensure_supported(symbol)
        data, _ = await self._get_json(
            f"/transactions/{self._pair(norm)}/", params={"time": "hour"}, client=client
        )
        trades: list[MarketTrade] = []
        for t in data[:limit]:
            price = to_decimal(t["price"], Decimal("0"))
            qty = to_decimal(t["amount"], Decimal("0"))
            side = "buy" if str(t.get("type")) == "0" else ("sell" if str(t.get("type")) == "1" else "unknown")
            if price > 0 and qty > 0:
                trades.append(
                    MarketTrade(
                        trade_id=str(t["tid"]),
                        exchange=self.exchange_id,
                        symbol=norm,
                        price=price,
                        quantity=qty,
                        side=side,
                        timestamp=datetime.fromtimestamp(int(t["date"]), tz=UTC),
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
        step = _STEP_MAP.get(interval, 3600)
        data, _ = await self._get_json(
            f"/ohlc/{self._pair(norm)}/",
            params={"step": step, "limit": min(max(limit, 10), 1000)},
            client=client,
        )
        ohlc = (data.get("data") or {}).get("ohlc", [])
        recs = [
            {
                "timestamp": datetime.fromtimestamp(int(r["timestamp"]), tz=UTC),
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
                "volume": float(r["volume"]),
            }
            for r in ohlc
        ]
        df = pd.DataFrame(recs)
        if not df.empty:
            df = df.sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True)
        return df
