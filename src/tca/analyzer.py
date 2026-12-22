"""Institutional-style Transaction Cost Analysis (TCA) engine with merge_asof alignment."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

REQUIRED_ORDER_COLS = {
    "order_id",
    "exchange",
    "asset",
    "side",
    "requested_quantity",
    "submission_timestamp",
}
REQUIRED_EXEC_COLS = {
    "execution_id",
    "order_id",
    "fill_timestamp",
    "fill_price",
    "fill_quantity",
    "fee_amount",
}
REQUIRED_QUOTE_COLS = {"timestamp", "exchange", "asset", "bid", "ask", "mid_price"}


def _validate_columns(df: pd.DataFrame, required: set[str], label: str) -> None:
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"{label} CSV is missing required columns: {sorted(missing)}")


def analyze_tca(
    orders_df: pd.DataFrame,
    executions_df: pd.DataFrame,
    quotes_df: pd.DataFrame | None = None,
    post_trade_horizon_sec: int = 60,
) -> dict[str, Any]:
    """Compute arrival-price TCA metrics using backward-only timestamp joins."""
    if orders_df.empty:
        return {"orders": pd.DataFrame(), "summary": {}, "diagnostics": [], "by_exchange": pd.DataFrame(), "by_asset": pd.DataFrame()}

    _validate_columns(orders_df, REQUIRED_ORDER_COLS, "Orders")
    if not executions_df.empty:
        _validate_columns(executions_df, REQUIRED_EXEC_COLS, "Executions")
    if quotes_df is not None and not quotes_df.empty:
        _validate_columns(quotes_df, REQUIRED_QUOTE_COLS, "Market quotes")

    orders = orders_df.copy()
    orders["submission_timestamp"] = pd.to_datetime(orders["submission_timestamp"], utc=True, errors="coerce")
    if "acknowledgment_timestamp" in orders.columns:
        orders["acknowledgment_timestamp"] = pd.to_datetime(
            orders["acknowledgment_timestamp"], utc=True, errors="coerce"
        )
    else:
        orders["acknowledgment_timestamp"] = pd.Series(
            pd.NaT, index=orders.index, dtype="datetime64[ns, UTC]"
        )

    orders["side"] = orders["side"].astype(str).str.lower().str.strip()
    orders = orders.sort_values("submission_timestamp").reset_index(drop=True)

    # Timestamp-aware backward-only join for arrival quotes (prevents look-ahead)
    if quotes_df is not None and not quotes_df.empty:
        quotes = quotes_df.copy()
        quotes["timestamp"] = pd.to_datetime(quotes["timestamp"], utc=True, errors="coerce")
        quotes = quotes.dropna(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)

        # Match per (exchange, asset)
        matched_parts = []
        for (exch, asset), grp in orders.groupby(["exchange", "asset"], sort=False):
            q_sub = quotes[(quotes["exchange"] == exch) & (quotes["asset"] == asset)].sort_values("timestamp")
            grp_s = grp.sort_values("submission_timestamp")
            if not q_sub.empty:
                m = pd.merge_asof(
                    grp_s,
                    q_sub[["timestamp", "bid", "ask", "mid_price"]].rename(
                        columns={
                            "timestamp": "arrival_quote_ts",
                            "bid": "arrival_bid",
                            "ask": "arrival_ask",
                            "mid_price": "arrival_mid",
                        }
                    ),
                    left_on="submission_timestamp",
                    right_on="arrival_quote_ts",
                    direction="backward",
                )
                # Post-trade quote for realized spread
                post_target = grp_s[["order_id", "submission_timestamp"]].copy()
                post_target["post_ts"] = post_target["submission_timestamp"] + pd.Timedelta(seconds=post_trade_horizon_sec)
                post_m = pd.merge_asof(
                    post_target.sort_values("post_ts"),
                    q_sub[["timestamp", "mid_price"]].rename(
                        columns={"timestamp": "post_quote_ts", "mid_price": "post_mid"}
                    ),
                    left_on="post_ts",
                    right_on="post_quote_ts",
                    direction="nearest",
                    tolerance=pd.Timedelta(seconds=max(30, post_trade_horizon_sec)),
                )
                m = m.merge(post_m[["order_id", "post_mid", "post_quote_ts"]], on="order_id", how="left")
            else:
                m = grp_s.copy()
                m["arrival_quote_ts"] = pd.Series(pd.NaT, index=m.index, dtype="datetime64[ns, UTC]")
                m["arrival_bid"] = np.nan
                m["arrival_ask"] = np.nan
                m["arrival_mid"] = np.nan
                m["post_mid"] = np.nan
                m["post_quote_ts"] = pd.Series(pd.NaT, index=m.index, dtype="datetime64[ns, UTC]")
            matched_parts.append(m)
        orders = pd.concat(matched_parts, ignore_index=True)
    else:
        orders["arrival_quote_ts"] = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns, UTC]")
        orders["arrival_bid"] = orders.get("benchmark_bid", np.nan)
        orders["arrival_ask"] = orders.get("benchmark_ask", np.nan)
        orders["arrival_mid"] = orders.get("benchmark_mid_price", np.nan)
        orders["post_mid"] = np.nan
        orders["post_quote_ts"] = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns, UTC]")

    # Fall back to order-supplied benchmarks only when quote join is missing
    if "benchmark_mid_price" in orders.columns:
        orders["arrival_mid"] = orders["arrival_mid"].fillna(pd.to_numeric(orders["benchmark_mid_price"], errors="coerce"))
    if "benchmark_bid" in orders.columns:
        orders["arrival_bid"] = orders["arrival_bid"].fillna(pd.to_numeric(orders["benchmark_bid"], errors="coerce"))
    if "benchmark_ask" in orders.columns:
        orders["arrival_ask"] = orders["arrival_ask"].fillna(pd.to_numeric(orders["benchmark_ask"], errors="coerce"))

    # Aggregate executions per order
    if not executions_df.empty:
        ex = executions_df.copy()
        ex["fill_timestamp"] = pd.to_datetime(ex["fill_timestamp"], utc=True, errors="coerce")
        ex["fill_price"] = pd.to_numeric(ex["fill_price"], errors="coerce")
        ex["fill_quantity"] = pd.to_numeric(ex["fill_quantity"], errors="coerce")
        ex["fee_amount"] = pd.to_numeric(ex["fee_amount"], errors="coerce").fillna(0.0)
        ex["notional"] = ex["fill_price"] * ex["fill_quantity"]
        agg = (
            ex.groupby("order_id", as_index=False)
            .agg(
                filled_qty=("fill_quantity", "sum"),
                gross_notional=("notional", "sum"),
                total_fees=("fee_amount", "sum"),
                num_fills=("execution_id", "count"),
                first_fill_ts=("fill_timestamp", "min"),
                last_fill_ts=("fill_timestamp", "max"),
            )
        )
        agg["avg_exec_price"] = agg["gross_notional"] / agg["filled_qty"].replace(0, np.nan)
        merged = orders.merge(agg, on="order_id", how="left")
    else:
        merged = orders.copy()
        merged["filled_qty"] = 0.0
        merged["gross_notional"] = 0.0
        merged["total_fees"] = 0.0
        merged["num_fills"] = 0
        merged["first_fill_ts"] = pd.NaT
        merged["last_fill_ts"] = pd.NaT
        merged["avg_exec_price"] = np.nan

    merged["filled_qty"] = merged["filled_qty"].fillna(0.0)
    merged["gross_notional"] = merged["gross_notional"].fillna(0.0)
    merged["total_fees"] = merged["total_fees"].fillna(0.0)
    merged["num_fills"] = merged["num_fills"].fillna(0).astype(int)
    merged["requested_quantity"] = pd.to_numeric(merged["requested_quantity"], errors="coerce")
    merged["unfilled_qty"] = np.maximum(0.0, merged["requested_quantity"] - merged["filled_qty"])
    merged["fill_rate"] = merged["filled_qty"] / merged["requested_quantity"].replace(0, np.nan)

    # Arrival price: side-aware top-of-book fallback to mid
    is_buy = merged["side"] == "buy"
    merged["arrival_side_price"] = np.where(is_buy, merged["arrival_ask"], merged["arrival_bid"])
    merged["arrival_price"] = merged["arrival_mid"].fillna(merged["arrival_side_price"])

    # Slippage vs arrival mid (positive = adverse cost)
    sign = np.where(is_buy, 1.0, -1.0)
    merged["slippage_bps"] = (
        sign * (merged["avg_exec_price"] - merged["arrival_price"]) / merged["arrival_price"].replace(0, np.nan) * 10000.0
    )
    merged["effective_spread_bps"] = (
        2.0 * sign * (merged["avg_exec_price"] - merged["arrival_mid"]) / merged["arrival_mid"].replace(0, np.nan) * 10000.0
    )
    merged["realized_spread_bps"] = (
        2.0 * sign * (merged["avg_exec_price"] - merged["post_mid"]) / merged["arrival_mid"].replace(0, np.nan) * 10000.0
    )
    merged["quoted_spread_bps"] = (
        (merged["arrival_ask"] - merged["arrival_bid"]) / merged["arrival_mid"].replace(0, np.nan) * 10000.0
    )
    merged["fee_bps"] = merged["total_fees"] / merged["gross_notional"].replace(0, np.nan) * 10000.0
    merged["implementation_shortfall_usd"] = (
        sign * (merged["avg_exec_price"] - merged["arrival_price"]) * merged["filled_qty"]
    ).fillna(0.0) + merged["total_fees"]
    # Opportunity cost for unfilled portion using post-trade mid if available
    merged["opportunity_cost_usd"] = np.where(
        (merged["unfilled_qty"] > 0) & merged["post_mid"].notna() & merged["arrival_price"].notna(),
        sign * (merged["post_mid"] - merged["arrival_price"]) * merged["unfilled_qty"],
        0.0,
    )
    merged["total_is_with_opp_usd"] = merged["implementation_shortfall_usd"] + merged["opportunity_cost_usd"]
    merged["is_bps"] = (
        merged["implementation_shortfall_usd"]
        / (merged["arrival_price"] * merged["filled_qty"]).replace(0, np.nan)
        * 10000.0
    )

    # Latency calculations (ms)
    merged["ack_latency_ms"] = (
        (merged["acknowledgment_timestamp"] - merged["submission_timestamp"]).dt.total_seconds() * 1000.0
    )
    merged["exec_latency_ms"] = (
        (merged["last_fill_ts"] - merged["submission_timestamp"]).dt.total_seconds() * 1000.0
    )
    merged["quote_staleness_sec"] = (
        (merged["submission_timestamp"] - merged["arrival_quote_ts"]).dt.total_seconds()
    )

    # Diagnostics
    diagnostics = _generate_diagnostics(merged)

    # Aggregations
    by_exchange = (
        merged.groupby("exchange", as_index=False)
        .agg(
            orders=("order_id", "count"),
            gross_notional=("gross_notional", "sum"),
            avg_slippage_bps=("slippage_bps", "mean"),
            avg_fee_bps=("fee_bps", "mean"),
            avg_is_bps=("is_bps", "mean"),
            avg_fill_rate=("fill_rate", "mean"),
            avg_latency_ms=("exec_latency_ms", "mean"),
            total_fees=("total_fees", "sum"),
        )
        .sort_values("avg_is_bps", na_position="last")
        .reset_index(drop=True)
    )
    by_asset = (
        merged.groupby("asset", as_index=False)
        .agg(
            orders=("order_id", "count"),
            gross_notional=("gross_notional", "sum"),
            avg_slippage_bps=("slippage_bps", "mean"),
            avg_is_bps=("is_bps", "mean"),
            avg_fill_rate=("fill_rate", "mean"),
            total_fees=("total_fees", "sum"),
        )
        .sort_values("avg_is_bps", na_position="last")
        .reset_index(drop=True)
    )

    summary = {
        "total_orders": int(len(merged)),
        "partial_fill_orders": int((merged["unfilled_qty"] > 1e-8).sum()),
        "avg_fill_rate_pct": round(float(merged["fill_rate"].mean() * 100), 2) if merged["fill_rate"].notna().any() else 0.0,
        "total_notional_usd": round(float(merged["gross_notional"].sum()), 2),
        "total_fees_usd": round(float(merged["total_fees"].sum()), 2),
        "total_is_usd": round(float(merged["implementation_shortfall_usd"].sum()), 2),
        "total_opportunity_cost_usd": round(float(merged["opportunity_cost_usd"].sum()), 2),
        "avg_slippage_bps": round(float(merged["slippage_bps"].mean()), 2) if merged["slippage_bps"].notna().any() else 0.0,
        "median_slippage_bps": round(float(merged["slippage_bps"].median()), 2) if merged["slippage_bps"].notna().any() else 0.0,
        "avg_effective_spread_bps": round(float(merged["effective_spread_bps"].mean()), 2) if merged["effective_spread_bps"].notna().any() else 0.0,
        "avg_is_bps": round(float(merged["is_bps"].mean()), 2) if merged["is_bps"].notna().any() else 0.0,
        "avg_exec_latency_ms": round(float(merged["exec_latency_ms"].mean()), 1) if merged["exec_latency_ms"].notna().any() else None,
        "num_diagnostics": len(diagnostics),
    }

    return {
        "orders": merged,
        "summary": summary,
        "diagnostics": diagnostics,
        "by_exchange": by_exchange,
        "by_asset": by_asset,
    }


def _generate_diagnostics(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Investigate notable execution cost anomalies with transparent evidence & alternatives."""
    findings: list[dict[str, Any]] = []
    for r in df.itertuples(index=False):
        if pd.notna(r.slippage_bps) and r.slippage_bps > 15.0:
            findings.append(
                {
                    "order_id": r.order_id,
                    "exchange": r.exchange,
                    "asset": r.asset,
                    "issue": "Elevated Execution Slippage",
                    "severity": "high" if r.slippage_bps > 35.0 else "medium",
                    "evidence": f"Slippage of {r.slippage_bps:.2f} bps vs arrival mid (IS: {r.is_bps:.2f} bps).",
                    "possible_explanation": "Order likely walked multiple L2 price levels or encountered adverse drift between submission and fill.",
                    "alternative_explanations": "Short-term market volatility spike, stale benchmark quote, or wide quoted spread.",
                    "evidence_quality": "high" if pd.notna(r.arrival_quote_ts) else "low",
                    "recommended_steps": "Compare child fill timestamps against L2 depth snapshots and check ack/fill latency.",
                }
            )
        if r.unfilled_qty > 1e-8 and pd.notna(r.fill_rate) and r.fill_rate < 0.99:
            findings.append(
                {
                    "order_id": r.order_id,
                    "exchange": r.exchange,
                    "asset": r.asset,
                    "issue": "Partial Fill",
                    "severity": "medium",
                    "evidence": f"Fill rate {r.fill_rate * 100:.1f}% ({r.filled_qty:.4f} / {r.requested_quantity:.4f}).",
                    "possible_explanation": "Insufficient venue liquidity within limit price or IOC window.",
                    "alternative_explanations": "Aggressive limit price moved out of range, exchange throttle, or API disconnect.",
                    "evidence_quality": "high",
                    "recommended_steps": "Review order type constraints, split size across venues, or inspect opportunity cost.",
                }
            )
        if pd.notna(r.exec_latency_ms) and r.exec_latency_ms > 500.0:
            findings.append(
                {
                    "order_id": r.order_id,
                    "exchange": r.exchange,
                    "asset": r.asset,
                    "issue": "High Execution Latency",
                    "severity": "medium",
                    "evidence": f"End-to-end fill latency of {r.exec_latency_ms:.0f} ms.",
                    "possible_explanation": "Delayed exchange matching/acknowledgment or network round-trip spike.",
                    "alternative_explanations": "Clock skew between local receipt and exchange timestamp, or passive resting fill.",
                    "evidence_quality": "medium",
                    "recommended_steps": "Verify NTP clock sync and cross-reference exchange status logs.",
                }
            )
        if pd.notna(r.quote_staleness_sec) and r.quote_staleness_sec > 30.0:
            findings.append(
                {
                    "order_id": r.order_id,
                    "exchange": r.exchange,
                    "asset": r.asset,
                    "issue": "Stale Benchmark Quote",
                    "severity": "low",
                    "evidence": f"Arrival quote preceded order submission by {r.quote_staleness_sec:.1f} s.",
                    "possible_explanation": "Sparse quote feed or ingestion gap near submission time.",
                    "alternative_explanations": "Quiet market with genuinely unchanged top-of-book.",
                    "evidence_quality": "medium",
                    "recommended_steps": "Increase quote capture frequency before relying on arrival-price TCA.",
                }
            )
        if pd.notna(r.quoted_spread_bps) and r.quoted_spread_bps > 10.0:
            findings.append(
                {
                    "order_id": r.order_id,
                    "exchange": r.exchange,
                    "asset": r.asset,
                    "issue": "Wide Quoted Spread",
                    "severity": "low",
                    "evidence": f"Quoted spread at arrival was {r.quoted_spread_bps:.2f} bps.",
                    "possible_explanation": "Low-liquidity trading session or elevated venue-specific risk widening.",
                    "alternative_explanations": "One-sided market maker withdrawal.",
                    "evidence_quality": "high",
                    "recommended_steps": "Consider passive limit orders or routing to tighter-spread venues.",
                }
            )
    return findings
