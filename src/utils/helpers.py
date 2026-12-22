"""Structured logging, Decimal helpers, formatting, and CSV/formula safety utilities."""

from __future__ import annotations

import logging
import re
import sys
import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any

# Characters that can trigger spreadsheet formula execution in Excel / LibreOffice / Sheets
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def to_decimal(value: Any, default: Decimal | None = None) -> Decimal:
    """Safely convert numeric or string input to Decimal."""
    if isinstance(value, Decimal):
        if value.is_nan() or value.is_infinite():
            if default is not None:
                return default
            raise ValueError(f"Non-finite Decimal value: {value}")
        return value
    try:
        d = Decimal(str(value))
        if d.is_nan() or d.is_infinite():
            raise InvalidOperation("Non-finite value")
        return d
    except (InvalidOperation, ValueError, TypeError) as exc:
        if default is not None:
            return default
        raise ValueError(f"Cannot convert {value!r} to Decimal") from exc


def quantize_dec(value: Decimal, places: int = 2) -> Decimal:
    """Round a Decimal to a fixed number of decimal places."""
    q = Decimal(10) ** -places
    return value.quantize(q, rounding=ROUND_HALF_UP)


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(UTC)


def ensure_utc(dt: datetime) -> datetime:
    """Ensure a datetime is timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def new_request_id() -> str:
    return uuid.uuid4().hex[:12]


def sanitize_excel_cell(value: Any) -> Any:
    """Prevent spreadsheet formula injection for externally supplied strings."""
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def safe_filename(name: str) -> str:
    """Sanitize a filename component to prevent path traversal."""
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", name).strip("._")
    if not cleaned:
        return "export"
    return cleaned[:100]


def resolve_safe_path(base_dir: Path, filename: str) -> Path:
    """Resolve a path strictly inside base_dir, raising ValueError on traversal."""
    base_resolved = base_dir.resolve()
    target = (base_resolved / safe_filename(filename)).resolve()
    if base_resolved not in target.parents and target != base_resolved:
        raise ValueError("Path traversal detected")
    return target


def split_symbol(symbol: str) -> tuple[str, str]:
    """Split normalized symbol like 'BTC/USD' into ('BTC', 'USD')."""
    if "/" not in symbol:
        raise ValueError(f"Invalid normalized symbol {symbol!r}; expected 'BASE/QUOTE'")
    base, quote = symbol.upper().split("/", 1)
    if not base or not quote:
        raise ValueError(f"Invalid symbol {symbol!r}")
    return base, quote


def format_currency(value: float | Decimal | None, decimals: int = 2) -> str:
    if value is None:
        return "N/A"
    v = float(value)
    sign = "-" if v < 0 else ""
    return f"{sign}${abs(v):,.{decimals}f}"


def format_bps(value: float | Decimal | None, decimals: int = 2) -> str:
    if value is None:
        return "N/A"
    return f"{float(value):,.{decimals}f} bps"


def format_pct(value: float | Decimal | None, decimals: int = 2) -> str:
    if value is None:
        return "N/A"
    return f"{float(value) * 100:,.{decimals}f}%"


class StructuredFormatter(logging.Formatter):
    """Compact structured key=value log formatter that avoids sensitive fields."""

    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        parts = [
            f"ts={ts}",
            f"level={record.levelname}",
            f"component={record.name}",
        ]
        for key in ("exchange", "request_id", "symbol", "latency_ms"):
            val = getattr(record, key, None)
            if val is not None:
                parts.append(f"{key}={val}")
        parts.append(f"msg={record.getMessage()!r}")
        if record.exc_info:
            parts.append(f"exc={self.formatException(record.exc_info)!r}")
        return " ".join(parts)


def get_logger(name: str, level: str = "INFO") -> logging.Logger:
    """Return a configured structured logger."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(StructuredFormatter())
        logger.addHandler(handler)
        logger.propagate = False
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    return logger
