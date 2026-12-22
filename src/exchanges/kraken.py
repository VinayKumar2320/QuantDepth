"""Kraken public REST API adapter (read-only)."""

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

_PAIR_MAP = {
    "BTC/USD": "XXBTZUSD",
    "ETH/USD": "XETHZUSD",
    "SOL/USD": "SOLUSD",
    "XRP/USD": "XXRPZUSD",
    "ADA/USD": "ADAUSD",
    "DOGE/USD": "XDGUSD",
    "BTC/USDT": "XBTUSDT",
    "ETH/USDT": "ETHUSDT",
    "SOL/USDT": "SOLUSDT",
}

_INTERVAL_MAP = {
    "1m": 1,
    "5m": 5,
    "15m": 15,
    "1h": 60,
    "4h": 240,
    "1d": 1440,
}


class KrakenAdapter(BaseExchangeAdapter):
    exchange_id = "kraken"
    display_name = "Kraken"
    base_url = "https://api.kraken.com/0/public"
    supported_symbols = list(_PAIR_MAP.keys())

    @staticmethod
    def _extract_result(data: dict, key_hint: str) -> tuple[str, object]:
        errors = data.get("error") or []
        if errors:
            raise ExchangeAPIError(f"Kraken API error: {errors}")
        result = data.get("result") or {}
        if not result:
            raise ExchangeAPIError("Kraken returned empty result")
        if key_hint in result:
            return key_hint, result[key_hint]
        first_key = next(iter(result.keys()))
        return first_key, result[first_key]

    async def fetch_quote(
        self, symbol: str, client: httpx.AsyncClient | None = None
    ) -> MarketQuote:
        norm = self._ensure_supported(symbol)
        pair = _PAIR_MAP[norm]
        data, latency = await self._get_json("/Ticker", params={"pair": pair}, client=client)
        _, ticker = self._extract_result(data, pair)
        assert isinstance(ticker, dict)
        bid = to_decimal(ticker["b"][0])
        ask = to_decimal(ticker["a"][0])
        mid = (bid + ask) / Decimal("2")
        last = to_decimal(ticker["c"][0])
        vol_24h = to_decimal(ticker["v"][1])
        open_today = to_decimal(ticker["o"], Decimal("0"))
        chg = ((last - open_today) / open_today * Decimal("100")) if open_today > 0 else None
        now = utc_now()
        return MarketQuote(
            exchange=self.exchange_id,
            symbol=norm,
            best_bid=bid,
            best_ask=ask,
            mid_price=mid,
            last_price=last,
            volume_24h=vol_24h,
            change_24h_pct=chg,
            exchange_timestamp=now,
            local_receipt_timestamp=now,
            latency_ms=round(latency, 2),
            data_source=DataSource.LIVE,
            freshness_seconds=0.0,
            is_stale=False,
        )

    async def fetch_order_book(
        self, symbol: str, limit: int = 50, client: httpx.AsyncClient | None = None
    ) -> OrderBook:
        norm = self._ensure_supported(symbol)
        pair = _PAIR_MAP[norm]
        data, latency = await self._get_json(
            "/Depth", params={"pair": pair, "count": min(max(limit, 1), 500)}, client=client
        )
        _, book = self._extract_result(data, pair)
        assert isinstance(book, dict)
        bids = [
            OrderBookLevel(price=to_decimal(lvl[0]), quantity=to_decimal(lvl[1]), side="bid")
            for lvl in book.get("bids", [])
            if to_decimal(lvl[0], Decimal("0")) > 0 and to_decimal(lvl[1], Decimal("0")) > 0
        ]
        asks = [
            OrderBookLevel(price=to_decimal(lvl[0]), quantity=to_decimal(lvl[1]), side="ask")
            for lvl in book.get("asks", [])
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
            data_source=DataSource.LIVE,
            latency_ms=round(latency, 2),
        )

    async def fetch_trades(
        self, symbol: str, limit: int = 50, client: httpx.AsyncClient | None = None
    ) -> list[MarketTrade]:
        norm = self._ensure_supported(symbol)
        pair = _PAIR_MAP[norm]
        data, _ = await self._get_json("/Trades", params={"pair": pair}, client=client)
        _, rows = self._extract_result(data, pair)
        assert isinstance(rows, list)
        trades: list[MarketTrade] = []
        for idx, t in enumerate(rows[-limit:]):
            price = to_decimal(t[0], Decimal("0"))
            qty = to_decimal(t[1], Decimal("0"))
            ts = datetime.fromtimestamp(float(t[2]), tz=UTC)
            side = "buy" if t[3] == "b" else ("sell" if t[3] == "s" else "unknown")
            if price > 0 and qty > 0:
                trades.append(
                    MarketTrade(
                        trade_id=f"krk-{t[2]}-{idx}",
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
        pair = _PAIR_MAP[norm]
        iv = _INTERVAL_MAP.get(interval, 60)
        data, _ = await self._get_json("/OHLC", params={"pair": pair, "interval": iv}, client=client)
        _, rows = self._extract_result(data, pair)
        assert isinstance(rows, list)
        recs = [
            {
                "timestamp": datetime.fromtimestamp(int(r[0]), tz=UTC),
                "open": float(r[1]),
                "high": float(r[2]),
                "low": float(r[3]),
                "close": float(r[4]),
                "volume": float(r[6]),
            }
            for r in rows[-limit:]
        ]
        df = pd.DataFrame(recs)
        if not df.empty:
            df = df.sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True)
        return df
