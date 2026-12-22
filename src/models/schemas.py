"""Validated Pydantic data models for CryptoQuant."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.utils import ensure_utc, split_symbol, utc_now


class DataSource(StrEnum):
    LIVE = "live"
    CACHED = "cached"
    HISTORICAL = "historical"
    SYNTHETIC = "synthetic"


class DataQualityStatus(StrEnum):
    OK = "ok"
    STALE = "stale"
    CROSSED = "crossed"
    DEGRADED = "degraded"
    MISSING = "missing"
    INVALID = "invalid"


class OrderSide(StrEnum):
    BUY = "buy"
    SELL = "sell"


class OrderType(StrEnum):
    MARKET = "market"
    LIMIT = "limit"


class AnomalySeverity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AnomalyClassification(StrEnum):
    GENUINE_MARKET_MOVE = "potential_genuine_market_movement"
    EXCHANGE_SPECIFIC_EVENT = "exchange_specific_market_event"
    DATA_QUALITY_ISSUE = "potential_data_quality_issue"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


class MarketQuote(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    exchange: str = Field(min_length=1)
    symbol: str = Field(min_length=3)
    best_bid: Decimal = Field(gt=0)
    best_ask: Decimal = Field(gt=0)
    mid_price: Decimal = Field(gt=0)
    last_price: Decimal | None = Field(default=None, gt=0)
    volume_24h: Decimal | None = Field(default=None, ge=0)
    change_24h_pct: Decimal | None = None
    exchange_timestamp: datetime
    local_receipt_timestamp: datetime = Field(default_factory=utc_now)
    latency_ms: float | None = Field(default=None, ge=0)
    data_source: DataSource = DataSource.LIVE
    freshness_seconds: float = Field(default=0.0, ge=0)
    is_stale: bool = False

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, v: str) -> str:
        base, quote = split_symbol(v)
        return f"{base}/{quote}"

    @field_validator("exchange_timestamp", "local_receipt_timestamp")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        return ensure_utc(v)

    @model_validator(mode="after")
    def _check_prices(self) -> MarketQuote:
        if self.best_ask < self.best_bid:
            raise ValueError(
                f"Crossed quote on {self.exchange} {self.symbol}: bid={self.best_bid} > ask={self.best_ask}"
            )
        return self


class OrderBookLevel(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    price: Decimal = Field(gt=0)
    quantity: Decimal = Field(gt=0)
    side: Literal["bid", "ask"]
    notional_value: Decimal = Field(default=Decimal("0"), ge=0)

    @model_validator(mode="after")
    def _compute_notional(self) -> OrderBookLevel:
        if self.notional_value == 0:
            self.notional_value = self.price * self.quantity
        return self


class OrderBook(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    exchange: str = Field(min_length=1)
    symbol: str = Field(min_length=3)
    bids: list[OrderBookLevel] = Field(default_factory=list)
    asks: list[OrderBookLevel] = Field(default_factory=list)
    snapshot_timestamp: datetime = Field(default_factory=utc_now)
    local_receipt_timestamp: datetime = Field(default_factory=utc_now)
    sequence_number: int | None = None
    data_source: DataSource = DataSource.LIVE
    data_quality_status: DataQualityStatus = DataQualityStatus.OK
    latency_ms: float | None = Field(default=None, ge=0)

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, v: str) -> str:
        base, quote = split_symbol(v)
        return f"{base}/{quote}"

    @field_validator("snapshot_timestamp", "local_receipt_timestamp")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        return ensure_utc(v)

    @model_validator(mode="after")
    def _normalize_and_flag(self) -> OrderBook:
        # Ensure bids sorted desc, asks sorted asc
        self.bids = sorted(self.bids, key=lambda lvl: lvl.price, reverse=True)
        self.asks = sorted(self.asks, key=lambda lvl: lvl.price)
        if not self.bids or not self.asks:
            self.data_quality_status = DataQualityStatus.MISSING
        elif self.bids[0].price > self.asks[0].price:
            self.data_quality_status = DataQualityStatus.CROSSED
        return self

    @property
    def best_bid(self) -> Decimal | None:
        return self.bids[0].price if self.bids else None

    @property
    def best_ask(self) -> Decimal | None:
        return self.asks[0].price if self.asks else None

    @property
    def mid_price(self) -> Decimal | None:
        if self.bids and self.asks:
            return (self.bids[0].price + self.asks[0].price) / Decimal("2")
        return None


class MarketTrade(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    trade_id: str = Field(min_length=1)
    exchange: str = Field(min_length=1)
    symbol: str = Field(min_length=3)
    price: Decimal = Field(gt=0)
    quantity: Decimal = Field(gt=0)
    side: Literal["buy", "sell", "unknown"] = "unknown"
    timestamp: datetime
    data_source: DataSource = DataSource.LIVE

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, v: str) -> str:
        base, quote = split_symbol(v)
        return f"{base}/{quote}"

    @field_validator("timestamp")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        return ensure_utc(v)


class SimulatedOrder(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    order_id: str = Field(min_length=1)
    asset: str = Field(min_length=1)
    symbol: str = Field(default="BTC/USD")
    exchange: str = Field(min_length=1)
    side: OrderSide
    order_type: OrderType = OrderType.MARKET
    requested_quantity: Decimal | None = Field(default=None, gt=0)
    requested_notional: Decimal | None = Field(default=None, gt=0)
    limit_price: Decimal | None = Field(default=None, gt=0)
    fee_rate: Decimal = Field(default=Decimal("0.0010"), ge=0, le=Decimal("0.10"))
    maker_fee_rate: Decimal = Field(default=Decimal("0.0005"), ge=0, le=Decimal("0.10"))
    benchmark_price: Decimal | None = Field(default=None, gt=0)
    benchmark_type: Literal["best_top", "mid_price", "custom"] = "best_top"
    execution_delay_ms: float = Field(default=0.0, ge=0)
    submission_timestamp: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def _check_order(self) -> SimulatedOrder:
        if self.requested_quantity is None and self.requested_notional is None:
            raise ValueError("Either requested_quantity or requested_notional must be provided")
        if self.order_type == OrderType.LIMIT and self.limit_price is None:
            raise ValueError("limit_price is required for LIMIT orders")
        return self


class ExecutionFill(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    fill_id: str = Field(min_length=1)
    order_id: str = Field(min_length=1)
    exchange: str = Field(min_length=1)
    price: Decimal = Field(gt=0)
    quantity: Decimal = Field(gt=0)
    notional: Decimal = Field(ge=0)
    fee: Decimal = Field(ge=0)
    level_index: int = Field(ge=0)
    timestamp: datetime = Field(default_factory=utc_now)


class ExecutionResult(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    order_id: str
    exchange: str
    symbol: str
    side: OrderSide
    order_type: OrderType
    requested_quantity: Decimal
    executed_quantity: Decimal
    unfilled_quantity: Decimal
    fill_rate: Decimal
    is_partial_fill: bool
    best_available_price: Decimal | None
    benchmark_price: Decimal | None
    mid_price_at_snapshot: Decimal | None
    average_execution_price: Decimal | None
    gross_notional: Decimal
    fees: Decimal
    fee_rate: Decimal
    spread_cost: Decimal
    book_walking_cost: Decimal
    slippage_dollars: Decimal
    slippage_bps: Decimal
    total_cost: Decimal
    net_proceeds: Decimal | None
    all_in_cost_bps: Decimal
    fills: list[ExecutionFill] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    data_source: DataSource = DataSource.LIVE


class PortfolioPosition(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    position_id: str | None = None
    asset: str = Field(min_length=1)
    exchange: str = Field(min_length=1)
    direction: Literal["long", "short"] = "long"
    quantity: Decimal = Field(gt=0)
    entry_price: Decimal = Field(gt=0)
    mark_price: Decimal | None = Field(default=None, gt=0)
    notional: Decimal = Decimal("0")
    exposure: Decimal = Decimal("0")
    realized_pnl: Decimal = Decimal("0")
    unrealized_pnl: Decimal = Decimal("0")
    total_pnl: Decimal = Decimal("0")
    fees_paid: Decimal = Decimal("0")
    quote_currency: str = "USD"
    is_simulated: bool = True


class BacktestConfiguration(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    strategy: Literal[
        "ma_crossover",
        "mean_reversion",
        "momentum",
        "buy_and_hold",
        "rsi",
        "bollinger",
        "breakout",
        "vol_momentum",
    ] = "ma_crossover"
    symbol: str = "BTC/USD"
    exchange: str = "demo_alpha"
    interval: str = "1h"
    start_date: str | None = None
    end_date: str | None = None
    initial_capital: float = Field(default=100_000.0, gt=0)
    fee_rate: float = Field(default=0.0010, ge=0.0, le=0.05)
    slippage_bps: float = Field(default=5.0, ge=0.0, le=500.0)
    position_size_pct: float = Field(default=0.95, gt=0.0, le=1.0)
    max_exposure_pct: float = Field(default=1.0, gt=0.0, le=1.0)
    stop_loss_pct: float | None = Field(default=None, gt=0.0, lt=1.0)
    take_profit_pct: float | None = Field(default=None, gt=0.0)
    parameters: dict[str, Any] = Field(default_factory=dict)


class AnomalyEvent(BaseModel):
    event_id: str
    timestamp: datetime
    exchange: str
    asset: str
    anomaly_type: str
    severity: AnomalySeverity
    classification: AnomalyClassification
    metric_value: float | None = None
    threshold_value: float | None = None
    evidence: str
    possible_explanations: list[str] = Field(default_factory=list)
    alternative_explanations: list[str] = Field(default_factory=list)
    evidence_quality: Literal["high", "medium", "low"] = "medium"
    recommended_steps: list[str] = Field(default_factory=list)
    data_source: DataSource = DataSource.SYNTHETIC

    @field_validator("timestamp")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        return ensure_utc(v)


class ExchangeHealth(BaseModel):
    exchange: str
    display_name: str
    status: Literal["connected", "degraded", "unavailable", "offline_demo"]
    supported_symbols: list[str] = Field(default_factory=list)
    request_count: int = 0
    success_count: int = 0
    error_count: int = 0
    avg_latency_ms: float | None = None
    last_checked: datetime | None = None
    last_error: str | None = None
    data_source: DataSource = DataSource.LIVE
