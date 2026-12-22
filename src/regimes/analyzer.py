"""Rolling, look-ahead-free market regime classification and strategy breakdown."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from src.config import PERIODS_PER_YEAR


def classify_market_regimes(
    df: pd.DataFrame,
    interval: str = "1h",
    lookback: int = 24,
    baseline_window: int = 120,
) -> pd.DataFrame:
    """Classify each bar into volatility, trend, and volume-proxy regimes without future leakage.

    NOTE: Volume-based liquidity regime is explicitly labeled as a proxy when L2 order book
    snapshots are unavailable.
    """
    if df.empty:
        return df.copy()
    out = df.sort_values("timestamp").reset_index(drop=True).copy()
    out["return"] = out["close"].pct_change()
    ann = np.sqrt(PERIODS_PER_YEAR.get(interval, 365.0))
    out["rolling_vol"] = out["return"].rolling(lookback, min_periods=max(5, lookback // 2)).std(ddof=1) * ann
    out["vol_threshold"] = out["rolling_vol"].rolling(baseline_window, min_periods=lookback).median()
    out["vol_regime"] = np.where(
        out["rolling_vol"] >= out["vol_threshold"], "High Volatility", "Low Volatility"
    )

    # Trend strength via rolling return / rolling std (efficiency-ratio style)
    net_move = (out["close"] - out["close"].shift(lookback)).abs()
    path_move = out["close"].diff().abs().rolling(lookback, min_periods=max(5, lookback // 2)).sum()
    out["efficiency_ratio"] = net_move / path_move.replace(0, np.nan)
    out["trend_regime"] = np.where(
        out["efficiency_ratio"] >= 0.30, "Trending", "Range-Bound"
    )

    # Volume-based liquidity proxy (explicitly labeled)
    out["rolling_volume"] = out["volume"].rolling(lookback, min_periods=max(5, lookback // 2)).mean()
    out["vol_liq_threshold"] = out["rolling_volume"].rolling(baseline_window, min_periods=lookback).median()
    out["liquidity_proxy_regime"] = np.where(
        out["rolling_volume"] >= out["vol_liq_threshold"],
        "High Volume (Proxy)",
        "Low Volume (Proxy)",
    )
    return out


def analyze_strategy_by_regime(
    equity_df: pd.DataFrame,
    regime_df: pd.DataFrame,
    regime_col: str = "vol_regime",
    interval: str = "1h",
) -> pd.DataFrame:
    """Break down strategy net returns, volatility, Sharpe, and activity by market regime."""
    merged = equity_df[["timestamp", "returns", "position"]].merge(
        regime_df[["timestamp", regime_col]], on="timestamp", how="inner"
    )
    merged = merged.dropna(subset=[regime_col, "returns"])
    if merged.empty:
        return pd.DataFrame()

    periods_yr = PERIODS_PER_YEAR.get(interval, 365.0)
    rows: list[dict[str, Any]] = []
    for regime, grp in merged.groupby(regime_col):
        r = grp["returns"]
        n = len(r)
        cum_ret = float((1.0 + r).prod() - 1.0)
        std = float(r.std(ddof=1)) if n > 2 else 0.0
        sharpe = float(r.mean() / std * np.sqrt(periods_yr)) if std > 1e-12 else None
        eq = (1.0 + r).cumprod()
        dd = float(((eq - eq.cummax()) / eq.cummax().replace(0, np.nan)).min()) if n > 1 else 0.0
        in_mkt_pct = float(grp["position"].mean() * 100.0)
        rows.append(
            {
                "regime": str(regime),
                "bars": int(n),
                "share_of_time_pct": round(n / len(merged) * 100.0, 1),
                "net_return_pct": round(cum_ret * 100.0, 2),
                "annualized_vol_pct": round(std * np.sqrt(periods_yr) * 100.0, 2),
                "sharpe_ratio": round(sharpe, 3) if sharpe is not None else None,
                "max_drawdown_pct": round(dd * 100.0, 2),
                "time_in_market_pct": round(in_mkt_pct, 1),
            }
        )
    return pd.DataFrame(rows).sort_values("bars", ascending=False).reset_index(drop=True)
