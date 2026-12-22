"""Binance.US public v3 REST API adapter (read-only)."""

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


class BinanceUSAdapter(BaseExchangeAdapter):
    exchange_id = "binance_us"
    display_name = "Binance.US"
    base_url = "https://api.binance.us/api/v3"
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
        return symbol.upper().replace("/", "")

    async def fetch_quote(
        self, symbol: str, client: httpx.AsyncClient | None = None
    ) -> MarketQuote:
        norm = self._ensure_supported(symbol)
        data, latency = await self._get_json(
            "/ticker/24hr", params={"symbol": self._pair(norm)}, client=client
        )
        bid = to_decimal(data["bidPrice"])
        ask = to_decimal(data["askPrice"])
        mid = (bid + ask) / Decimal("2")
        last = to_decimal(data["lastPrice"])
        vol = to_decimal(data.get("volume", "0"), Decimal("0"))
        chg = to_decimal(data.get("priceChangePercent")) if data.get("priceChangePercent") is not None else None
        ex_ts = datetime.fromtimestamp(int(data.get("closeTime", int(utc_now().timestamp() * 1000))) / 1000.0, tz=UTC)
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
        valid_limits = [5, 10, 20, 50, 100, 500, 1000]
        chosen = next((x for x in valid_limits if x >= limit), 100)
        data, latency = await self._get_json(
            "/depth", params={"symbol": self._pair(norm), "limit": chosen}, client=client
        )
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
        now = utc_now()
        return OrderBook(
            exchange=self.exchange_id,
            symbol=norm,
            bids=bids,
            asks=asks,
            snapshot_timestamp=now,
            local_receipt_timestamp=now,
            sequence_number=data.get("lastUpdateId"),
            data_source=DataSource.LIVE,
            latency_ms=round(latency, 2),
        )

    async def fetch_trades(
        self, symbol: str, limit: int = 50, client: httpx.AsyncClient | None = None
    ) -> list[MarketTrade]:
        norm = self._ensure_supported(symbol)
        data, _ = await self._get_json(
            "/trades", params={"symbol": self._pair(norm), "limit": min(max(limit, 1), 1000)}, client=client
        )
        trades: list[MarketTrade] = []
        for t in data:
            price = to_decimal(t["price"], Decimal("0"))
            qty = to_decimal(t["qty"], Decimal("0"))
            side = "sell" if t.get("isBuyerMaker") else "buy"
            if price > 0 and qty > 0:
                trades.append(
                    MarketTrade(
                        trade_id=str(t["id"]),
                        exchange=self.exchange_id,
                        symbol=norm,
                        price=price,
                        quantity=qty,
                        side=side,
                        timestamp=datetime.fromtimestamp(int(t["time"]) / 1000.0, tz=UTC),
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
        data, _ = await self._get_json(
            "/klines",
            params={"symbol": self._pair(norm), "interval": interval, "limit": min(max(limit, 10), 1000)},
            client=client,
        )
        recs = [
            {
                "timestamp": datetime.fromtimestamp(int(r[0]) / 1000.0, tz=UTC),
                "open": float(r[1]),
                "high": float(r[2]),
                "low": float(r[3]),
                "close": float(r[4]),
                "volume": float(r[5]),
            }
            for r in data
        ]
        df = pd.DataFrame(recs)
        if not df.empty:
            df = df.sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True)
        return df
