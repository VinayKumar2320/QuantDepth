"""General market return, volatility, and cross-exchange deviation analytics."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import PERIODS_PER_YEAR
from src.models import MarketQuote


def compute_candle_features(df: pd.DataFrame, interval: str = "1h", vol_window: int = 24) -> pd.DataFrame:
    """Enrich OHLCV candles with returns, log returns, rolling volatility, and VWAP."""
    if df.empty:
        return df.copy()
    out = df.sort_values("timestamp").copy()
    out["return"] = out["close"].pct_change()
    out["log_return"] = np.log(out["close"] / out["close"].shift(1))
    ann_factor = np.sqrt(PERIODS_PER_YEAR.get(interval, 365.0))
    out["rolling_vol"] = out["return"].rolling(vol_window, min_periods=max(2, vol_window // 3)).std() * ann_factor
    cum_vol = out["volume"].cumsum()
    out["vwap"] = (out["close"] * out["volume"]).cumsum() / cum_vol.replace(0, np.nan)
    return out


def compute_cross_exchange_deviations(quotes: dict[str, MarketQuote]) -> pd.DataFrame:
    """Compare venue mid-prices and compute basis-point deviations from consensus median."""
    if not quotes:
        return pd.DataFrame()
    mids = [float(q.mid_price) for q in quotes.values()]
    median_mid = float(np.median(mids))
    rows = []
    for ex_id, q in quotes.items():
        bid, ask, mid = float(q.best_bid), float(q.best_ask), float(q.mid_price)
        spread = ask - bid
        spread_bps = (spread / mid * 10000.0) if mid > 0 else 0.0
        dev_bps = ((mid - median_mid) / median_mid * 10000.0) if median_mid > 0 else 0.0
        rows.append(
            {
                "exchange": ex_id,
                "symbol": q.symbol,
                "best_bid": bid,
                "best_ask": ask,
                "mid_price": mid,
                "spread": spread,
                "spread_bps": round(spread_bps, 3),
                "deviation_vs_median_bps": round(dev_bps, 3),
                "volume_24h": float(q.volume_24h) if q.volume_24h is not None else None,
                "latency_ms": q.latency_ms,
                "freshness_s": q.freshness_seconds,
                "data_source": q.data_source.value,
            }
        )
    return pd.DataFrame(rows).sort_values("spread_bps").reset_index(drop=True)
