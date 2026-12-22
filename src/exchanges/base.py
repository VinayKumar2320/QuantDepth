"""Abstract base class for read-only public cryptocurrency exchange adapters."""

from __future__ import annotations

import asyncio
import time
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from typing import Any

import httpx
import pandas as pd

from src.config import settings
from src.models import (
    DataSource,
    ExchangeHealth,
    MarketQuote,
    MarketTrade,
    OrderBook,
)
from src.utils import get_logger

logger = get_logger("cryptoquant.exchanges")


class ExchangeAPIError(RuntimeError):
    """Raised when a public exchange endpoint fails after retries."""


class UnsupportedSymbolError(ExchangeAPIError):
    """Raised when an exchange does not list the requested trading pair."""


class BaseExchangeAdapter(ABC):
    """Read-only public REST adapter with bounded retries, backoff, and health metrics."""

    exchange_id: str = ""
    display_name: str = ""
    base_url: str = ""
    supported_symbols: list[str] = []

    def __init__(
        self,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        self.timeout_seconds = timeout_seconds or settings.http_timeout_seconds
        self.max_retries = max_retries if max_retries is not None else settings.http_max_retries
        self.request_count = 0
        self.success_count = 0
        self.error_count = 0
        self.latencies_ms: list[float] = []
        self.last_checked: datetime | None = None
        self.last_error: str | None = None

    def supports_symbol(self, symbol: str) -> bool:
        return symbol.upper() in self.supported_symbols

    def _ensure_supported(self, symbol: str) -> str:
        norm = symbol.upper()
        if not self.supports_symbol(norm):
            raise UnsupportedSymbolError(
                f"{self.display_name} does not support {norm} in this adapter."
            )
        return norm

    async def _get_json(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> tuple[Any, float]:
        """Perform an async GET request with bounded exponential backoff."""
        url = f"{self.base_url}{path}"
        headers = {"User-Agent": "CryptoQuant-Research/1.0 (read-only public market data)"}
        owns_client = client is None
        http_client = client or httpx.AsyncClient(timeout=self.timeout_seconds, headers=headers)
        last_exc: Exception | None = None
        try:
            for attempt in range(self.max_retries + 1):
                self.request_count += 1
                self.last_checked = datetime.now(UTC)
                t0 = time.perf_counter()
                try:
                    resp = await http_client.get(url, params=params, headers=headers)
                    latency_ms = (time.perf_counter() - t0) * 1000.0
                    if resp.status_code == 429:
                        retry_after = float(resp.headers.get("Retry-After", 0.5 * (2**attempt)))
                        self.error_count += 1
                        self.last_error = "HTTP 429 rate limit"
                        if attempt < self.max_retries:
                            await asyncio.sleep(min(retry_after, 3.0))
                            continue
                        raise ExchangeAPIError(f"{self.display_name} rate limited (HTTP 429)")
                    if resp.status_code >= 500:
                        self.error_count += 1
                        self.last_error = f"HTTP {resp.status_code}"
                        if attempt < self.max_retries:
                            await asyncio.sleep(0.3 * (2**attempt))
                            continue
                    resp.raise_for_status()
                    data = resp.json()
                    self.success_count += 1
                    self.latencies_ms = (self.latencies_ms + [latency_ms])[-50:]
                    return data, latency_ms
                except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError, ValueError) as exc:
                    last_exc = exc
                    self.error_count += 1
                    self.last_error = str(exc)[:200]
                    logger.warning(
                        f"Request failed attempt={attempt + 1}: {exc}",
                        extra={"exchange": self.exchange_id},
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(0.25 * (2**attempt))
            raise ExchangeAPIError(f"{self.display_name} request failed: {last_exc}") from last_exc
        finally:
            if owns_client:
                await http_client.aclose()

    def get_health(self) -> ExchangeHealth:
        avg_lat = (
            sum(self.latencies_ms) / len(self.latencies_ms) if self.latencies_ms else None
        )
        if self.request_count == 0:
            status = "unavailable"
        elif self.success_count == 0:
            status = "unavailable"
        elif self.error_count > 0 and self.error_count / self.request_count > 0.3:
            status = "degraded"
        else:
            status = "connected"
        return ExchangeHealth(
            exchange=self.exchange_id,
            display_name=self.display_name,
            status=status,
            supported_symbols=list(self.supported_symbols),
            request_count=self.request_count,
            success_count=self.success_count,
            error_count=self.error_count,
            avg_latency_ms=round(avg_lat, 2) if avg_lat is not None else None,
            last_checked=self.last_checked,
            last_error=self.last_error,
            data_source=DataSource.LIVE,
        )

    @abstractmethod
    async def fetch_quote(
        self, symbol: str, client: httpx.AsyncClient | None = None
    ) -> MarketQuote:
        """Fetch top-of-book market quote."""

    @abstractmethod
    async def fetch_order_book(
        self, symbol: str, limit: int = 50, client: httpx.AsyncClient | None = None
    ) -> OrderBook:
        """Fetch L2 order book snapshot."""

    @abstractmethod
    async def fetch_trades(
        self, symbol: str, limit: int = 50, client: httpx.AsyncClient | None = None
    ) -> list[MarketTrade]:
        """Fetch recent public market trades."""

    @abstractmethod
    async def fetch_candles(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 200,
        client: httpx.AsyncClient | None = None,
    ) -> pd.DataFrame:
        """Fetch historical OHLCV candles with columns [timestamp, open, high, low, close, volume]."""
