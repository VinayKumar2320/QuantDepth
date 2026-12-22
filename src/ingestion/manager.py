"""Concurrent async market data ingestion service with TTL cache and explicit errors."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

import httpx
import pandas as pd

from src.config import settings
from src.exchanges import BaseExchangeAdapter, build_default_adapters
from src.ingestion.demo_data import (
    DEMO_EXCHANGES,
    generate_demo_candles,
    generate_demo_order_book,
    generate_demo_quote,
    generate_demo_trades,
)
from src.models import (
    DataSource,
    ExchangeHealth,
    MarketQuote,
    MarketTrade,
    OrderBook,
)
from src.utils import get_logger

logger = get_logger("cryptoquant.ingestion")


@dataclass
class _CacheEntry:
    value: Any
    expires_at: float
    created_at: float = field(default_factory=time.monotonic)


class MarketDataService:
    """Unified market data gateway supporting explicit LIVE vs OFFLINE DEMO modes."""

    def __init__(
        self,
        adapters: dict[str, BaseExchangeAdapter] | None = None,
        max_cache_entries: int = 128,
    ) -> None:
        self.adapters = adapters or build_default_adapters()
        self._cache: dict[str, _CacheEntry] = {}
        self.max_cache_entries = max_cache_entries
        self.cache_hits = 0
        self.cache_misses = 0

    def _cache_get(self, key: str) -> Any | None:
        entry = self._cache.get(key)
        if entry and time.monotonic() < entry.expires_at:
            self.cache_hits += 1
            return entry.value
        if entry is not None:
            self._cache.pop(key, None)
        self.cache_misses += 1
        return None

    def _cache_set(self, key: str, value: Any, ttl: float | None = None) -> None:
        now = time.monotonic()
        # Evict expired entries and enforce bounded memory size
        if len(self._cache) >= self.max_cache_entries:
            expired = [k for k, v in self._cache.items() if now >= v.expires_at]
            for k in expired:
                self._cache.pop(k, None)
            while len(self._cache) >= self.max_cache_entries:
                oldest_key = min(self._cache, key=lambda k: self._cache[k].created_at)
                self._cache.pop(oldest_key, None)
        ttl_s = ttl if ttl is not None else float(settings.cache_ttl_seconds)
        self._cache[key] = _CacheEntry(value=value, expires_at=now + ttl_s)

    def clear_cache(self) -> None:
        self._cache.clear()
        self.cache_hits = 0
        self.cache_misses = 0

    def get_cache_stats(self) -> dict[str, Any]:
        return {
            "entries": len(self._cache),
            "hits": self.cache_hits,
            "misses": self.cache_misses,
            "hit_rate": (
                round(self.cache_hits / (self.cache_hits + self.cache_misses), 4)
                if (self.cache_hits + self.cache_misses) > 0
                else 0.0
            ),
        }

    def available_exchanges(self, mode: str) -> list[str]:
        if mode == "offline":
            return list(DEMO_EXCHANGES.keys())
        return list(self.adapters.keys())

    async def fetch_quotes_async(
        self,
        symbol: str,
        exchanges: list[str] | None = None,
        mode: str = "offline",
        use_cache: bool = True,
    ) -> tuple[dict[str, MarketQuote], dict[str, str]]:
        """Fetch quotes concurrently; returns (quotes_by_exchange, errors_by_exchange)."""
        if mode == "offline":
            targets = exchanges or list(DEMO_EXCHANGES.keys())
            return {e: generate_demo_quote(e, symbol) for e in targets}, {}

        targets = exchanges or list(self.adapters.keys())
        results: dict[str, MarketQuote] = {}
        errors: dict[str, str] = {}

        async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
            async def _one(ex_id: str) -> None:
                cache_key = f"quote:{ex_id}:{symbol}"
                if use_cache:
                    cached = self._cache_get(cache_key)
                    if cached is not None:
                        results[ex_id] = cached.model_copy(update={"data_source": DataSource.CACHED})
                        return
                adapter = self.adapters.get(ex_id)
                if not adapter:
                    errors[ex_id] = f"Unknown exchange adapter '{ex_id}'"
                    return
                try:
                    q = await adapter.fetch_quote(symbol, client=client)
                    self._cache_set(cache_key, q)
                    results[ex_id] = q
                except Exception as exc:
                    errors[ex_id] = str(exc)

            await asyncio.gather(*[_one(e) for e in targets])
        return results, errors

    async def fetch_order_books_async(
        self,
        symbol: str,
        exchanges: list[str] | None = None,
        limit: int = 40,
        mode: str = "offline",
        use_cache: bool = True,
    ) -> tuple[dict[str, OrderBook], dict[str, str]]:
        if mode == "offline":
            targets = exchanges or list(DEMO_EXCHANGES.keys())
            return {e: generate_demo_order_book(e, symbol, levels=limit) for e in targets}, {}

        targets = exchanges or list(self.adapters.keys())
        results: dict[str, OrderBook] = {}
        errors: dict[str, str] = {}

        async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
            async def _one(ex_id: str) -> None:
                cache_key = f"ob:{ex_id}:{symbol}:{limit}"
                if use_cache:
                    cached = self._cache_get(cache_key)
                    if cached is not None:
                        results[ex_id] = cached.model_copy(update={"data_source": DataSource.CACHED})
                        return
                adapter = self.adapters.get(ex_id)
                if not adapter:
                    errors[ex_id] = f"Unknown exchange adapter '{ex_id}'"
                    return
                try:
                    ob = await adapter.fetch_order_book(symbol, limit=limit, client=client)
                    self._cache_set(cache_key, ob, ttl=5.0)
                    results[ex_id] = ob
                except Exception as exc:
                    errors[ex_id] = str(exc)

            await asyncio.gather(*[_one(e) for e in targets])
        return results, errors

    async def fetch_trades_async(
        self, symbol: str, exchange: str, limit: int = 50, mode: str = "offline"
    ) -> tuple[list[MarketTrade], str | None]:
        if mode == "offline":
            return generate_demo_trades(exchange, symbol, limit=limit), None
        adapter = self.adapters.get(exchange)
        if not adapter:
            return [], f"Unknown exchange adapter '{exchange}'"
        try:
            trades = await adapter.fetch_trades(symbol, limit=limit)
            return trades, None
        except Exception as exc:
            return [], str(exc)

    async def fetch_candles_async(
        self,
        symbol: str,
        exchange: str,
        interval: str = "1h",
        limit: int = 300,
        mode: str = "offline",
        use_cache: bool = True,
    ) -> tuple[pd.DataFrame, DataSource, str | None]:
        if mode == "offline":
            return (
                generate_demo_candles(symbol=symbol, exchange=exchange, interval=interval, num_bars=max(limit, 360)),
                DataSource.SYNTHETIC,
                None,
            )
        cache_key = f"candles:{exchange}:{symbol}:{interval}:{limit}"
        if use_cache:
            cached = self._cache_get(cache_key)
            if cached is not None:
                return cached.copy(), DataSource.CACHED, None
        adapter = self.adapters.get(exchange)
        if not adapter:
            return pd.DataFrame(), DataSource.LIVE, f"Unknown exchange adapter '{exchange}'"
        try:
            df = await adapter.fetch_candles(symbol, interval=interval, limit=limit)
            if not df.empty:
                self._cache_set(cache_key, df, ttl=60.0)
            return df, DataSource.LIVE, None
        except Exception as exc:
            return pd.DataFrame(), DataSource.LIVE, str(exc)

    def get_exchange_health(self, mode: str = "offline") -> list[ExchangeHealth]:
        if mode == "offline":
            return [
                ExchangeHealth(
                    exchange=ex_id,
                    display_name=cfg["display_name"],
                    status="offline_demo",
                    supported_symbols=list(
                        ["BTC/USD", "ETH/USD", "SOL/USD", "XRP/USD", "ADA/USD", "DOGE/USD", "BTC/USDT", "ETH/USDT"]
                    ),
                    request_count=0,
                    success_count=0,
                    error_count=0,
                    avg_latency_ms=cfg["latency_ms"],
                    data_source=DataSource.SYNTHETIC,
                )
                for ex_id, cfg in DEMO_EXCHANGES.items()
            ]
        return [adapter.get_health() for adapter in self.adapters.values()]

    # Synchronous convenience wrappers for Streamlit pages
    def fetch_quotes(
        self, symbol: str, exchanges: list[str] | None = None, mode: str = "offline"
    ) -> tuple[dict[str, MarketQuote], dict[str, str]]:
        return asyncio.run(self.fetch_quotes_async(symbol, exchanges, mode=mode))

    def fetch_order_books(
        self, symbol: str, exchanges: list[str] | None = None, limit: int = 40, mode: str = "offline"
    ) -> tuple[dict[str, OrderBook], dict[str, str]]:
        return asyncio.run(self.fetch_order_books_async(symbol, exchanges, limit=limit, mode=mode))

    def fetch_trades(
        self, symbol: str, exchange: str, limit: int = 50, mode: str = "offline"
    ) -> tuple[list[MarketTrade], str | None]:
        return asyncio.run(self.fetch_trades_async(symbol, exchange, limit=limit, mode=mode))

    def fetch_candles(
        self, symbol: str, exchange: str, interval: str = "1h", limit: int = 300, mode: str = "offline"
    ) -> tuple[pd.DataFrame, DataSource, str | None]:
        return asyncio.run(self.fetch_candles_async(symbol, exchange, interval=interval, limit=limit, mode=mode))
