"""Quantitative risk engine for 24/7 cryptocurrency portfolios."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from src.config import PERIODS_PER_YEAR


def compute_max_drawdown(equity_or_returns: pd.Series, is_returns: bool = True) -> tuple[float | None, pd.Series]:
    """Compute maximum drawdown (negative fraction) and drawdown series."""
    clean = pd.to_numeric(equity_or_returns, errors="coerce").dropna()
    if clean.empty:
        return None, pd.Series(dtype=float)
    equity = (1.0 + clean).cumprod() if is_returns else clean
    running_max = equity.cummax()
    dd = (equity - running_max) / running_max.replace(0, np.nan)
    dd = dd.fillna(0.0)
    return float(dd.min()), dd


def calculate_risk_metrics(
    returns: pd.Series,
    interval: str = "1d",
    confidence_level: float = 0.95,
    risk_free_rate_annual: float = 0.04,
) -> dict[str, Any]:
    """Compute core risk and risk-adjusted return metrics using 24/7 crypto annualization."""
    clean = pd.to_numeric(returns, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    n = len(clean)
    if n < 5:
        return {
            "observations": n,
            "status": "insufficient_data",
            "period_volatility": None,
            "annualized_volatility": None,
            "annualized_return": None,
            "historical_var": None,
            "expected_shortfall_cvar": None,
            "max_drawdown": None,
            "sharpe_ratio": None,
            "sortino_ratio": None,
            "calmar_ratio": None,
            "drawdown_series": pd.Series(dtype=float),
        }

    periods_yr = PERIODS_PER_YEAR.get(interval, 365.0)
    vol_period = float(clean.std(ddof=1))
    vol_ann = vol_period * float(np.sqrt(periods_yr))
    mean_ret = float(clean.mean())
    total_growth = float((1.0 + clean).prod())
    ann_ret = (total_growth ** (periods_yr / n) - 1.0) if total_growth > 0 else -1.0

    # Historical VaR & CVaR (positive numbers representing loss magnitude)
    alpha = max(0.001, min(0.5, 1.0 - confidence_level))
    var_quantile = float(np.quantile(clean.values, alpha))
    tail = clean.values[clean.values <= var_quantile]
    cvar_quantile = float(np.mean(tail)) if len(tail) > 0 else var_quantile

    mdd, dd_series = compute_max_drawdown(clean, is_returns=True)

    rf_period = risk_free_rate_annual / periods_yr
    excess = clean - rf_period
    sharpe = (
        float(excess.mean() / vol_period * np.sqrt(periods_yr))
        if vol_period > 1e-12
        else None
    )
    downside = excess[excess < 0]
    downside_std = float(np.sqrt(np.mean(downside.values**2))) if len(downside) > 0 else 0.0
    sortino = (
        float(excess.mean() / downside_std * np.sqrt(periods_yr))
        if downside_std > 1e-12
        else None
    )
    calmar = (
        float(ann_ret / abs(mdd))
        if mdd is not None and abs(mdd) > 1e-12
        else None
    )

    return {
        "observations": n,
        "status": "ok",
        "interval": interval,
        "confidence_level": confidence_level,
        "risk_free_rate_annual": risk_free_rate_annual,
        "period_volatility": vol_period,
        "annualized_volatility": vol_ann,
        "annualized_return": ann_ret,
        "historical_var": max(0.0, -var_quantile),
        "expected_shortfall_cvar": max(0.0, -cvar_quantile),
        "max_drawdown": mdd,
        "sharpe_ratio": sharpe,
        "sortino_ratio": sortino,
        "calmar_ratio": calmar,
        "mean_return": mean_ret,
        "drawdown_series": dd_series,
    }


def run_stress_tests(
    positions_df: pd.DataFrame,
    estimated_exec_fees_usd: float = 0.0,
    estimated_spread_cost_usd: float = 0.0,
) -> pd.DataFrame:
    """Apply standardized market, liquidity, fee, and exchange-outage stress scenarios."""
    if positions_df.empty:
        return pd.DataFrame()

    scenarios = [
        ("BTC -10% Shock", lambda r: -0.10 * r["exposure_usd"] if r["asset"] == "BTC" else 0.0, "Single-asset shock"),
        ("ETH -15% Shock", lambda r: -0.15 * r["exposure_usd"] if r["asset"] == "ETH" else 0.0, "Single-asset shock"),
        ("All Crypto -20% Crash", lambda r: -0.20 * r["exposure_usd"], "Correlated drawdown"),
        ("All Crypto +20% Rally", lambda r: 0.20 * r["exposure_usd"], "Upside shock (short risk)"),
        (
            "Liquidity -50% (2x Slippage)",
            lambda r: -abs(r["exposure_usd"]) * 0.0015,
            "Estimated 15 bps exit slippage proxy",
        ),
        (
            "Exchange Fees Double (2x)",
            lambda r: -abs(r["exposure_usd"]) * 0.0010,
            f"Base fees + {estimated_exec_fees_usd:,.2f} est. extra",
        ),
        (
            "Spread Widening (+25 bps)",
            lambda r: -abs(r["exposure_usd"]) * 0.00125,
            f"Half-spread exit impact (+{estimated_spread_cost_usd:,.2f} baseline)",
        ),
    ]

    rows = []
    gross = float(positions_df["exposure_usd"].abs().sum())
    for name, fn, note in scenarios:
        pnl_impact = float(positions_df.apply(fn, axis=1).sum())
        rows.append(
            {
                "scenario": name,
                "estimated_pnl_impact_usd": round(pnl_impact, 2),
                "impact_pct_of_gross": round(pnl_impact / gross * 100.0, 2) if gross > 0 else 0.0,
                "assumption": note,
            }
        )

    # Venue outage scenario (largest exchange exposure trapped/unhedgeable)
    by_ex = positions_df.groupby("exchange")["exposure_usd"].apply(lambda s: s.abs().sum())
    if not by_ex.empty:
        top_ex = str(by_ex.idxmax())
        top_exp = float(by_ex.max())
        rows.append(
            {
                "scenario": f"Venue Outage ({top_ex})",
                "estimated_pnl_impact_usd": round(-top_exp * 0.05, 2),
                "impact_pct_of_gross": round(-top_exp * 0.05 / gross * 100.0, 2) if gross > 0 else 0.0,
                "assumption": f"${top_exp:,.0f} exposure stranded on {top_ex} (5% haircut proxy)",
            }
        )
    return pd.DataFrame(rows)


def compute_correlation_matrix(price_frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Compute pairwise return correlation matrix across asset OHLCV DataFrames."""
    ret_map: dict[str, pd.Series] = {}
    for sym, df in price_frames.items():
        if df is not None and not df.empty and "close" in df.columns:
            s = df.set_index("timestamp")["close"].sort_index().pct_change().dropna()
            if len(s) >= 10:
                ret_map[sym] = s
    if len(ret_map) < 2:
        return pd.DataFrame()
    combined = pd.DataFrame(ret_map).dropna()
    return combined.corr() if len(combined) >= 5 else pd.DataFrame()
