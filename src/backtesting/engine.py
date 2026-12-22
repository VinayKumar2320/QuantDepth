"""Realistic historical strategy backtesting engine (zero look-ahead bias).

Timing convention:
- Signal at close of bar t uses ONLY data available at or before close of bar t.
- Signal is shifted forward by 1 bar (`shift(1)`) so trades execute at the OPEN of bar t+1.
- Entry and exit transaction fees + configurable adverse slippage are applied on every fill.
- Stop-loss / take-profit checks evaluate intrabar low/high against entry price, executing
  conservatively at the worse of open or stop level for stop-loss (explicitly documented).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from src.config import PERIODS_PER_YEAR
from src.risk import calculate_risk_metrics

STRATEGY_CATALOG: dict[str, dict[str, Any]] = {
    "ma_crossover": {
        "label": "Moving Average Crossover",
        "defaults": {"short_window": 12, "long_window": 36},
    },
    "mean_reversion": {
        "label": "Mean Reversion (Z-Score)",
        "defaults": {"window": 24, "entry_z": 1.8, "exit_z": 0.2},
    },
    "momentum": {
        "label": "Time-Series Momentum",
        "defaults": {"lookback": 24, "entry_thresh": 0.015, "exit_thresh": -0.005},
    },
    "buy_and_hold": {
        "label": "Buy & Hold (Benchmark)",
        "defaults": {},
    },
    "rsi": {
        "label": "RSI Mean Reversion",
        "defaults": {"window": 14, "oversold": 30.0, "overbought": 70.0},
    },
    "bollinger": {
        "label": "Bollinger Bands",
        "defaults": {"window": 20, "num_std": 2.0},
    },
    "breakout": {
        "label": "Donchian Breakout",
        "defaults": {"lookback": 24},
    },
    "vol_momentum": {
        "label": "Volatility-Adjusted Momentum",
        "defaults": {"lookback": 24, "threshold": 0.8},
    },
}


def generate_target_position(df: pd.DataFrame, strategy: str, params: dict[str, Any] | None = None) -> pd.Series:
    """Compute target long/flat signal {0, 1} using ONLY data up to bar t close (no look-ahead)."""
    p = {**STRATEGY_CATALOG.get(strategy, {}).get("defaults", {}), **(params or {})}
    close = df["close"].astype(float)
    n = len(df)
    sig = pd.Series(0, index=df.index, dtype=int)

    if strategy == "buy_and_hold":
        sig[:] = 1
        return sig

    if strategy == "ma_crossover":
        sw = max(2, int(p.get("short_window", 12)))
        lw = max(sw + 1, int(p.get("long_window", 36)))
        short_ma = close.rolling(sw, min_periods=sw).mean()
        long_ma = close.rolling(lw, min_periods=lw).mean()
        sig = (short_ma > long_ma).astype(int)
        return sig.fillna(0)

    if strategy == "mean_reversion":
        w = max(5, int(p.get("window", 24)))
        entry_z = float(p.get("entry_z", 1.8))
        exit_z = float(p.get("exit_z", 0.2))
        ma = close.rolling(w, min_periods=w).mean()
        sd = close.rolling(w, min_periods=w).std(ddof=1).replace(0, np.nan)
        z = (close - ma) / sd
        pos = np.zeros(n, dtype=int)
        state = 0
        zv = z.values
        for i in range(n):
            if np.isnan(zv[i]):
                pos[i] = 0
                continue
            if state == 0 and zv[i] < -entry_z:
                state = 1
            elif state == 1 and zv[i] >= -exit_z:
                state = 0
            pos[i] = state
        return pd.Series(pos, index=df.index, dtype=int)

    if strategy == "momentum":
        lb = max(2, int(p.get("lookback", 24)))
        entry_t = float(p.get("entry_thresh", 0.015))
        exit_t = float(p.get("exit_thresh", -0.005))
        mom = close.pct_change(lb).values
        pos = np.zeros(n, dtype=int)
        state = 0
        for i in range(n):
            if np.isnan(mom[i]):
                pos[i] = 0
                continue
            if state == 0 and mom[i] > entry_t:
                state = 1
            elif state == 1 and mom[i] < exit_t:
                state = 0
            pos[i] = state
        return pd.Series(pos, index=df.index, dtype=int)

    if strategy == "rsi":
        w = max(3, int(p.get("window", 14)))
        oversold = float(p.get("oversold", 30.0))
        overbought = float(p.get("overbought", 70.0))
        delta = close.diff()
        gain = delta.clip(lower=0).rolling(w, min_periods=w).mean()
        loss = (-delta.clip(upper=0)).rolling(w, min_periods=w).mean()
        rs = gain / loss.replace(0, np.nan)
        rsi = (100.0 - 100.0 / (1.0 + rs)).values
        pos = np.zeros(n, dtype=int)
        state = 0
        for i in range(n):
            if np.isnan(rsi[i]):
                pos[i] = 0
                continue
            if state == 0 and rsi[i] < oversold:
                state = 1
            elif state == 1 and rsi[i] > overbought:
                state = 0
            pos[i] = state
        return pd.Series(pos, index=df.index, dtype=int)

    if strategy == "bollinger":
        w = max(5, int(p.get("window", 20)))
        k = float(p.get("num_std", 2.0))
        ma = close.rolling(w, min_periods=w).mean()
        sd = close.rolling(w, min_periods=w).std(ddof=1)
        lower = (ma - k * sd).values
        mav = ma.values
        cv = close.values
        pos = np.zeros(n, dtype=int)
        state = 0
        for i in range(n):
            if np.isnan(lower[i]):
                pos[i] = 0
                continue
            if state == 0 and cv[i] < lower[i]:
                state = 1
            elif state == 1 and cv[i] >= mav[i]:
                state = 0
            pos[i] = state
        return pd.Series(pos, index=df.index, dtype=int)

    if strategy == "breakout":
        lb = max(3, int(p.get("lookback", 24)))
        high_roll = df["high"].astype(float).shift(1).rolling(lb, min_periods=lb).max().values
        low_roll = df["low"].astype(float).shift(1).rolling(lb // 2 or 2, min_periods=max(2, lb // 2)).min().values
        cv = close.values
        pos = np.zeros(n, dtype=int)
        state = 0
        for i in range(n):
            if np.isnan(high_roll[i]) or np.isnan(low_roll[i]):
                pos[i] = 0
                continue
            if state == 0 and cv[i] > high_roll[i]:
                state = 1
            elif state == 1 and cv[i] < low_roll[i]:
                state = 0
            pos[i] = state
        return pd.Series(pos, index=df.index, dtype=int)

    if strategy == "vol_momentum":
        lb = max(5, int(p.get("lookback", 24)))
        thresh = float(p.get("threshold", 0.8))
        ret = close.pct_change()
        cum_ret = close.pct_change(lb)
        vol = ret.rolling(lb, min_periods=lb).std(ddof=1) * np.sqrt(lb)
        score = (cum_ret / vol.replace(0, np.nan)).fillna(0.0)
        return (score > thresh).astype(int)

    raise ValueError(f"Unknown strategy: {strategy!r}")


def run_backtest(
    df: pd.DataFrame,
    strategy: str = "ma_crossover",
    parameters: dict[str, Any] | None = None,
    interval: str = "1h",
    initial_capital: float = 100_000.0,
    fee_rate: float = 0.0010,
    slippage_bps: float = 5.0,
    position_size_pct: float = 0.95,
    stop_loss_pct: float | None = None,
    take_profit_pct: float | None = None,
) -> dict[str, Any]:
    """Run an event-driven backtest executing signals at the NEXT bar's open."""
    if df.empty or len(df) < 10:
        raise ValueError("Insufficient historical candles for backtesting (need >= 10 bars).")
    if initial_capital <= 0:
        raise ValueError("initial_capital must be positive")
    if fee_rate < 0 or slippage_bps < 0:
        raise ValueError("fee_rate and slippage_bps cannot be negative")
    if not (0 < position_size_pct <= 1.0):
        raise ValueError("position_size_pct must be in (0, 1]")

    data = df.sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True).copy()
    raw_signal = generate_target_position(data, strategy, parameters)
    # Shift forward by 1 bar: signal generated at bar t close executes at bar t+1 OPEN
    exec_signal = raw_signal.shift(1).fillna(0).astype(int)

    slip = slippage_bps / 10000.0
    cash = initial_capital
    gross_cash = initial_capital
    qty = 0.0
    gross_qty = 0.0
    entry_price = 0.0
    entry_ts = None
    entry_idx = 0
    entry_fee = 0.0
    total_fees = 0.0
    total_slippage_usd = 0.0
    total_turnover = 0.0

    equity_curve = np.zeros(len(data))
    gross_equity_curve = np.zeros(len(data))
    position_series = np.zeros(len(data), dtype=int)
    trades: list[dict[str, Any]] = []

    opens = data["open"].astype(float).values
    highs = data["high"].astype(float).values
    lows = data["low"].astype(float).values
    closes = data["close"].astype(float).values
    timestamps = data["timestamp"].values
    sigs = exec_signal.values

    for i in range(len(data)):
        desired = int(sigs[i])
        op = opens[i]
        hi = highs[i]
        lo = lows[i]
        cl = closes[i]
        ts = timestamps[i]

        # Intrabar stop-loss / take-profit check (conservative: SL evaluated before TP)
        forced_exit = False
        forced_px = op
        if qty > 0 and entry_price > 0:
            if stop_loss_pct is not None and lo <= entry_price * (1.0 - stop_loss_pct):
                forced_exit = True
                forced_px = min(op, entry_price * (1.0 - stop_loss_pct))
            elif take_profit_pct is not None and hi >= entry_price * (1.0 + take_profit_pct):
                forced_exit = True
                forced_px = max(op, entry_price * (1.0 + take_profit_pct))

        if forced_exit and qty > 0:
            exec_px = forced_px * (1.0 - slip)
            gross_notional = qty * exec_px
            fee = gross_notional * fee_rate
            slip_cost = qty * forced_px * slip
            cash += gross_notional - fee
            gross_cash += qty * forced_px
            total_fees += fee
            total_slippage_usd += slip_cost
            total_turnover += gross_notional
            pnl = (exec_px - entry_price) * qty - entry_fee - fee
            trades.append(
                {
                    "entry_ts": pd.Timestamp(entry_ts),
                    "exit_ts": pd.Timestamp(ts),
                    "side": "long",
                    "quantity": qty,
                    "entry_price": entry_price,
                    "exit_price": exec_px,
                    "fees": entry_fee + fee,
                    "pnl": pnl,
                    "return_pct": (exec_px / entry_price - 1.0) * 100.0,
                    "holding_bars": i - entry_idx,
                    "exit_reason": "stop_or_tp",
                }
            )
            qty = 0.0
            gross_qty = 0.0
            entry_price = 0.0
            entry_ts = None
            entry_fee = 0.0
        elif desired == 1 and qty == 0.0 and cash > 0:
            exec_px = op * (1.0 + slip)
            alloc = cash * position_size_pct
            buy_qty = alloc / (exec_px * (1.0 + fee_rate))
            notional = buy_qty * exec_px
            fee = notional * fee_rate
            if buy_qty > 0 and notional + fee <= cash + 1e-6:
                cash -= notional + fee
                slip_cost = buy_qty * op * slip
                qty = buy_qty
                entry_price = exec_px
                entry_ts = ts
                entry_idx = i
                entry_fee = fee
                total_fees += fee
                total_slippage_usd += slip_cost
                total_turnover += notional
                # Gross benchmark (0 fees, 0 slippage)
                g_alloc = gross_cash * position_size_pct
                gross_qty = g_alloc / op
                gross_cash -= g_alloc
        elif desired == 0 and qty > 0.0:
            exec_px = op * (1.0 - slip)
            notional = qty * exec_px
            fee = notional * fee_rate
            slip_cost = qty * op * slip
            cash += notional - fee
            total_fees += fee
            total_slippage_usd += slip_cost
            total_turnover += notional
            pnl = (exec_px - entry_price) * qty - entry_fee - fee
            trades.append(
                {
                    "entry_ts": pd.Timestamp(entry_ts),
                    "exit_ts": pd.Timestamp(ts),
                    "side": "long",
                    "quantity": qty,
                    "entry_price": entry_price,
                    "exit_price": exec_px,
                    "fees": entry_fee + fee,
                    "pnl": pnl,
                    "return_pct": (exec_px / entry_price - 1.0) * 100.0,
                    "holding_bars": i - entry_idx,
                    "exit_reason": "signal",
                }
            )
            qty = 0.0
            entry_price = 0.0
            entry_ts = None
            entry_fee = 0.0
            # Close gross tracker
            gross_cash += gross_qty * op
            gross_qty = 0.0

        equity_curve[i] = cash + qty * cl
        gross_equity_curve[i] = gross_cash + gross_qty * cl
        position_series[i] = 1 if qty > 0 else 0

    equity_df = pd.DataFrame(
        {
            "timestamp": data["timestamp"],
            "close": closes,
            "equity": equity_curve,
            "gross_equity": gross_equity_curve,
            "position": position_series,
            "signal": raw_signal.values,
        }
    )
    equity_df["returns"] = equity_df["equity"].pct_change().fillna(0.0)
    equity_df["buy_hold_equity"] = initial_capital * (equity_df["close"] / equity_df["close"].iloc[0])

    risk = calculate_risk_metrics(equity_df["returns"].iloc[1:], interval=interval)
    bh_ret = float(equity_df["buy_hold_equity"].iloc[-1] / initial_capital - 1.0)
    net_ret = float(equity_curve[-1] / initial_capital - 1.0)
    gross_ret = float(gross_equity_curve[-1] / initial_capital - 1.0)

    trades_df = pd.DataFrame(trades)
    if not trades_df.empty:
        wins = trades_df[trades_df["pnl"] > 0]
        losses = trades_df[trades_df["pnl"] <= 0]
        win_rate = float(len(wins) / len(trades_df))
        gross_profit = float(wins["pnl"].sum()) if not wins.empty else 0.0
        gross_loss = float(abs(losses["pnl"].sum())) if not losses.empty else 0.0
        profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else None
        avg_hold = float(trades_df["holding_bars"].mean())
        best_trade = float(trades_df["pnl"].max())
        worst_trade = float(trades_df["pnl"].min())
    else:
        win_rate = 0.0
        profit_factor = None
        avg_hold = 0.0
        best_trade = 0.0
        worst_trade = 0.0

    periods_yr = PERIODS_PER_YEAR.get(interval, 365.0)
    n_bars = len(data)
    ann_ret = ((1.0 + net_ret) ** (periods_yr / max(1, n_bars)) - 1.0) if (1.0 + net_ret) > 0 else -1.0

    metrics = {
        "strategy": strategy,
        "parameters": parameters or STRATEGY_CATALOG.get(strategy, {}).get("defaults", {}),
        "initial_capital": initial_capital,
        "final_value": float(equity_curve[-1]),
        "gross_return": gross_ret,
        "net_return": net_ret,
        "benchmark_return": bh_ret,
        "excess_return_vs_bh": net_ret - bh_ret,
        "annualized_return": ann_ret,
        "annualized_volatility": risk["annualized_volatility"],
        "sharpe_ratio": risk["sharpe_ratio"],
        "sortino_ratio": risk["sortino_ratio"],
        "calmar_ratio": risk["calmar_ratio"],
        "max_drawdown": risk["max_drawdown"],
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "num_trades": len(trades),
        "avg_holding_bars": round(avg_hold, 2),
        "turnover_ratio": round(total_turnover / initial_capital, 3),
        "total_fees": round(total_fees, 2),
        "total_slippage_usd": round(total_slippage_usd, 2),
        "best_trade_usd": round(best_trade, 2),
        "worst_trade_usd": round(worst_trade, 2),
        "cost_drag_pct": round((gross_ret - net_ret) * 100.0, 3),
    }

    return {
        "metrics": metrics,
        "equity_df": equity_df,
        "trades_df": trades_df,
        "drawdown_series": risk["drawdown_series"],
    }


def run_cost_sensitivity_matrix(
    df: pd.DataFrame,
    strategy: str,
    parameters: dict[str, Any] | None = None,
    interval: str = "1h",
    fee_rates: list[float] | None = None,
    slippage_bps_list: list[float] | None = None,
    initial_capital: float = 100_000.0,
) -> pd.DataFrame:
    """Evaluate net return across a grid of trading fees and slippage assumptions."""
    fees = fee_rates or [0.0, 0.0005, 0.0010, 0.0020, 0.0040, 0.0060, 0.0100]
    slips = slippage_bps_list or [0.0, 5.0, 10.0, 25.0, 50.0, 100.0]
    matrix = pd.DataFrame(
        index=[f"{f * 100:.2f}%" for f in fees],
        columns=[f"{s:.0f} bps" for s in slips],
        dtype=float,
    )
    for f in fees:
        for s in slips:
            res = run_backtest(
                df,
                strategy=strategy,
                parameters=parameters,
                interval=interval,
                initial_capital=initial_capital,
                fee_rate=f,
                slippage_bps=s,
            )
            matrix.loc[f"{f * 100:.2f}%", f"{s:.0f} bps"] = round(res["metrics"]["net_return"] * 100.0, 2)
    return matrix


def run_walk_forward_validation(
    df: pd.DataFrame,
    strategy: str = "ma_crossover",
    param_grid: list[dict[str, Any]] | None = None,
    interval: str = "1h",
    train_ratio: float = 0.6,
    val_ratio: float = 0.2,
    fee_rate: float = 0.0010,
    slippage_bps: float = 5.0,
) -> dict[str, Any]:
    """Chronological train / validation / test split with in-sample grid selection.

    The final test split is NEVER used for parameter optimization.
    """
    n = len(df)
    if n < 60:
        raise ValueError("Need at least 60 bars for train/validation/test split")
    data = df.sort_values("timestamp").reset_index(drop=True)
    i_train = int(n * train_ratio)
    i_val = int(n * (train_ratio + val_ratio))

    train_df = data.iloc[:i_train].copy()
    val_df = data.iloc[i_train:i_val].copy()
    test_df = data.iloc[i_val:].copy()

    if param_grid is None:
        if strategy == "ma_crossover":
            param_grid = [
                {"short_window": s, "long_window": lw}
                for s in (8, 12, 18)
                for lw in (28, 36, 48)
                if lw > s + 5
            ]
        elif strategy == "mean_reversion":
            param_grid = [
                {"window": w, "entry_z": z, "exit_z": 0.2}
                for w in (16, 24, 36)
                for z in (1.4, 1.8, 2.2)
            ]
        else:
            param_grid = [STRATEGY_CATALOG.get(strategy, {}).get("defaults", {})]

    grid_results = []
    best_params = param_grid[0]
    best_val_score = -1e9

    for p in param_grid:
        tr = run_backtest(train_df, strategy=strategy, parameters=p, interval=interval, fee_rate=fee_rate, slippage_bps=slippage_bps)
        va = run_backtest(val_df, strategy=strategy, parameters=p, interval=interval, fee_rate=fee_rate, slippage_bps=slippage_bps)
        val_sharpe = va["metrics"]["sharpe_ratio"]
        score = val_sharpe if val_sharpe is not None else va["metrics"]["net_return"]
        grid_results.append(
            {
                "params": str(p),
                "train_net_return_pct": round(tr["metrics"]["net_return"] * 100, 2),
                "train_sharpe": tr["metrics"]["sharpe_ratio"],
                "val_net_return_pct": round(va["metrics"]["net_return"] * 100, 2),
                "val_sharpe": val_sharpe,
            }
        )
        if score > best_val_score:
            best_val_score = score
            best_params = p

    test_res = run_backtest(
        test_df,
        strategy=strategy,
        parameters=best_params,
        interval=interval,
        fee_rate=fee_rate,
        slippage_bps=slippage_bps,
    )
    train_res = run_backtest(
        train_df,
        strategy=strategy,
        parameters=best_params,
        interval=interval,
        fee_rate=fee_rate,
        slippage_bps=slippage_bps,
    )

    return {
        "best_params": best_params,
        "split_sizes": {"train": len(train_df), "validation": len(val_df), "test": len(test_df)},
        "in_sample_metrics": train_res["metrics"],
        "out_of_sample_metrics": test_res["metrics"],
        "grid_results_df": pd.DataFrame(grid_results).sort_values("val_net_return_pct", ascending=False),
        "test_equity_df": test_res["equity_df"],
    }
