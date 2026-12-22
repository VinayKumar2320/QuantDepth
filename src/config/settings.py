"""Application configuration and constants."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "local"
    app_version: str = "1.0.0"
    log_level: str = "INFO"

    default_data_mode: Literal["offline", "live"] = "offline"

    database_path: Path = PROJECT_ROOT / "data" / "cache" / "cryptoquant.db"
    cache_dir: Path = PROJECT_ROOT / "data" / "cache"
    export_dir: Path = PROJECT_ROOT / "data" / "exports"
    parquet_dir: Path = PROJECT_ROOT / "data" / "historical"
    sample_dir: Path = PROJECT_ROOT / "data" / "sample"

    http_timeout_seconds: float = Field(default=8.0, gt=0.5, le=60.0)
    http_max_retries: int = Field(default=2, ge=0, le=5)
    cache_ttl_seconds: int = Field(default=15, ge=1, le=3600)
    stale_threshold_seconds: float = Field(default=30.0, gt=1.0)

    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: str = "http://localhost:8501,http://127.0.0.1:8501"

    redis_enabled: bool = False
    redis_url: str = "redis://localhost:6379/0"

    max_upload_size_mb: int = Field(default=10, ge=1, le=100)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()

SUPPORTED_ASSETS: list[str] = ["BTC", "ETH", "SOL", "XRP", "ADA", "DOGE"]

SUPPORTED_SYMBOLS: list[str] = [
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

QUOTE_CURRENCIES: dict[str, str] = {
    "USD": "US Dollar (fiat)",
    "USDT": "Tether USD (stablecoin — NOT interchangeable with fiat USD)",
    "USDC": "USD Coin (stablecoin — NOT interchangeable with fiat USD)",
}

# Default maker/taker fee assumptions (public retail/tier-1 schedules, editable by user)
DEFAULT_EXCHANGE_FEES: dict[str, dict[str, Decimal]] = {
    "coinbase": {"maker": Decimal("0.0040"), "taker": Decimal("0.0060")},
    "kraken": {"maker": Decimal("0.0025"), "taker": Decimal("0.0040")},
    "bitstamp": {"maker": Decimal("0.0030"), "taker": Decimal("0.0040")},
    "binance_us": {"maker": Decimal("0.0000"), "taker": Decimal("0.0010")},
    # Demo / simulated venues for offline mode
    "demo_alpha": {"maker": Decimal("0.0008"), "taker": Decimal("0.0010")},
    "demo_beta": {"maker": Decimal("0.0010"), "taker": Decimal("0.0015")},
    "demo_gamma": {"maker": Decimal("0.0005"), "taker": Decimal("0.0020")},
}

INTERVAL_TO_SECONDS: dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
}

# 24/7 cryptocurrency market annualization factors
PERIODS_PER_YEAR: dict[str, float] = {
    "1m": 365.0 * 24.0 * 60.0,
    "5m": 365.0 * 24.0 * 12.0,
    "15m": 365.0 * 24.0 * 4.0,
    "1h": 365.0 * 24.0,
    "4h": 365.0 * 6.0,
    "1d": 365.0,
}
