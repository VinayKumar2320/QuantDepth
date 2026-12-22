"""Read-only trade execution simulator and multi-exchange execution comparator."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import pandas as pd

from src.config import DEFAULT_EXCHANGE_FEES
from src.models import (
    ExecutionFill,
    ExecutionResult,
    OrderBook,
    OrderSide,
    OrderType,
    SimulatedOrder,
)
from src.utils import quantize_dec, to_decimal, utc_now


def simulate_order_execution(
    order_book: OrderBook,
    side: OrderSide | str,
    requested_quantity: Decimal | float | str | None = None,
    requested_notional: Decimal | float | str | None = None,
    order_type: OrderType | str = OrderType.MARKET,
    limit_price: Decimal | float | str | None = None,
    fee_rate: Decimal | float | str = Decimal("0.0010"),
    benchmark_price: Decimal | float | str | None = None,
    benchmark_type: str = "best_top",
    order_id: str | None = None,
    execution_delay_ms: float = 0.0,
) -> ExecutionResult:
    """Simulate order execution against an L2 OrderBook snapshot using exact Decimal math.

    Cost Decomposition (no double-counting):
    - Relative to mid-price:
      * half_spread_cost = |best_top - mid| * executed_qty
      * book_walking_cost = |avg_exec - best_top| * executed_qty
      * total_price_impact = half_spread_cost + book_walking_cost
    - Slippage relative to chosen benchmark_price:
      * Buy:  (avg_exec - benchmark) / benchmark * 10,000
      * Sell: (benchmark - avg_exec) / benchmark * 10,000
    - Trading fee = gross_notional * fee_rate
    - Buy total_cost = gross_notional + fees
    - Sell net_proceeds = gross_notional - fees
    """
    side_enum = OrderSide(side) if not isinstance(side, OrderSide) else side
    type_enum = OrderType(order_type) if not isinstance(order_type, OrderType) else order_type
    fee_dec = to_decimal(fee_rate)
    if fee_dec < 0:
        raise ValueError("fee_rate cannot be negative")

    lim_dec = to_decimal(limit_price) if limit_price is not None else None
    if type_enum == OrderType.LIMIT and lim_dec is None:
        raise ValueError("limit_price is required for limit orders")

    if requested_quantity is None and requested_notional is None:
        raise ValueError("Either requested_quantity or requested_notional must be provided")

    req_qty = to_decimal(requested_quantity) if requested_quantity is not None else None
    req_notional = to_decimal(requested_notional) if requested_notional is not None else None
    if req_qty is not None and req_qty <= 0:
        raise ValueError("requested_quantity must be positive")
    if req_notional is not None and req_notional <= 0:
        raise ValueError("requested_notional must be positive")

    oid = order_id or f"SIM-{uuid.uuid4().hex[:8].upper()}"
    levels = order_book.asks if side_enum == OrderSide.BUY else order_book.bids
    best_top = levels[0].price if levels else None
    mid_px = order_book.mid_price

    notes: list[str] = []
    if execution_delay_ms > 0:
        notes.append(
            f"Execution delay assumption of {execution_delay_ms:.0f} ms logged; snapshot book prices unchanged (no future quotes available)."
        )

    # Resolve benchmark
    if benchmark_price is not None:
        bench = to_decimal(benchmark_price)
    elif benchmark_type == "mid_price" and mid_px is not None:
        bench = mid_px
    else:
        bench = best_top

    if not levels:
        target_q = req_qty if req_qty is not None else Decimal("0")
        notes.append("Order book side is empty; zero liquidity available.")
        return ExecutionResult(
            order_id=oid,
            exchange=order_book.exchange,
            symbol=order_book.symbol,
            side=side_enum,
            order_type=type_enum,
            requested_quantity=target_q,
            executed_quantity=Decimal("0"),
            unfilled_quantity=target_q,
            fill_rate=Decimal("0"),
            is_partial_fill=True,
            best_available_price=None,
            benchmark_price=bench,
            mid_price_at_snapshot=mid_px,
            average_execution_price=None,
            gross_notional=Decimal("0"),
            fees=Decimal("0"),
            fee_rate=fee_dec,
            spread_cost=Decimal("0"),
            book_walking_cost=Decimal("0"),
            slippage_dollars=Decimal("0"),
            slippage_bps=Decimal("0"),
            total_cost=Decimal("0"),
            net_proceeds=Decimal("0") if side_enum == OrderSide.SELL else None,
            all_in_cost_bps=Decimal("0"),
            fills=[],
            notes=notes,
            data_source=order_book.data_source,
        )

    # If user specified quote notional, compute fills constrained by notional
    by_notional = req_qty is None and req_notional is not None
    rem_qty = req_qty if req_qty is not None else Decimal("0")
    rem_notional = req_notional if req_notional is not None else Decimal("0")

    fills: list[ExecutionFill] = []
    exec_qty = Decimal("0")
    gross_notional = Decimal("0")
    now = utc_now()

    for idx, lvl in enumerate(levels):
        # Limit order constraint: only simulate immediately executable liquidity
        if type_enum == OrderType.LIMIT and lim_dec is not None:
            if side_enum == OrderSide.BUY and lvl.price > lim_dec:
                notes.append(
                    f"Stopped at level {idx + 1}: ask {lvl.price} exceeds buy limit {lim_dec}. Passive remainder not assumed filled."
                )
                break
            if side_enum == OrderSide.SELL and lvl.price < lim_dec:
                notes.append(
                    f"Stopped at level {idx + 1}: bid {lvl.price} is below sell limit {lim_dec}. Passive remainder not assumed filled."
                )
                break

        if by_notional:
            if rem_notional <= 0:
                break
            lvl_notional = lvl.price * lvl.quantity
            take_notional = min(rem_notional, lvl_notional)
            take_qty = take_notional / lvl.price
            rem_notional -= take_notional
        else:
            if rem_qty <= 0:
                break
            take_qty = min(rem_qty, lvl.quantity)
            take_notional = lvl.price * take_qty
            rem_qty -= take_qty

        fill_fee = take_notional * fee_dec
        exec_qty += take_qty
        gross_notional += take_notional
        fills.append(
            ExecutionFill(
                fill_id=f"{oid}-F{idx + 1:02d}",
                order_id=oid,
                exchange=order_book.exchange,
                price=lvl.price,
                quantity=take_qty,
                notional=take_notional,
                fee=fill_fee,
                level_index=idx,
                timestamp=now,
            )
        )

    if by_notional and req_notional is not None:
        # Express requested quantity using best available price benchmark
        if exec_qty > 0 and rem_notional <= Decimal("0.0000001"):
            target_qty = exec_qty
            unfilled_qty = Decimal("0")
        else:
            ref_px = best_top or Decimal("1")
            target_qty = exec_qty + (rem_notional / ref_px)
            unfilled_qty = target_qty - exec_qty
    else:
        target_qty = req_qty or Decimal("0")
        unfilled_qty = max(Decimal("0"), target_qty - exec_qty)

    fill_rate = (exec_qty / target_qty) if target_qty > 0 else Decimal("0")
    is_partial = unfilled_qty > Decimal("0.000000001")
    if is_partial:
        notes.append(
            f"Insufficient immediately executable liquidity: filled {quantize_dec(exec_qty, 6)} of {quantize_dec(target_qty, 6)} ({quantize_dec(fill_rate * Decimal('100'), 2)}%)."
        )

    fees = gross_notional * fee_dec
    avg_exec = (gross_notional / exec_qty) if exec_qty > 0 else None

    # Half-spread and book-walking decomposition (disjoint, additive)
    if avg_exec is not None and best_top is not None:
        if mid_px is not None:
            spread_cost = (
                (best_top - mid_px) * exec_qty
                if side_enum == OrderSide.BUY
                else (mid_px - best_top) * exec_qty
            )
        else:
            spread_cost = Decimal("0")
        book_walking_cost = (
            (avg_exec - best_top) * exec_qty
            if side_enum == OrderSide.BUY
            else (best_top - avg_exec) * exec_qty
        )
    else:
        spread_cost = Decimal("0")
        book_walking_cost = Decimal("0")

    # Adverse slippage relative to chosen benchmark
    if avg_exec is not None and bench is not None and bench > 0:
        if side_enum == OrderSide.BUY:
            slippage_dollars = (avg_exec - bench) * exec_qty
            slippage_bps = (avg_exec - bench) / bench * Decimal("10000")
        else:
            slippage_dollars = (bench - avg_exec) * exec_qty
            slippage_bps = (bench - avg_exec) / bench * Decimal("10000")
    else:
        slippage_dollars = Decimal("0")
        slippage_bps = Decimal("0")

    if side_enum == OrderSide.BUY:
        total_cost = gross_notional + fees
        net_proceeds = None
    else:
        total_cost = fees + slippage_dollars
        net_proceeds = gross_notional - fees

    # All-in execution shortfall cost in bps vs benchmark
    if exec_qty > 0 and bench is not None and bench > 0:
        bench_notional = bench * exec_qty
        all_in_cost_bps = (slippage_dollars + fees) / bench_notional * Decimal("10000")
    else:
        all_in_cost_bps = Decimal("0")

    return ExecutionResult(
        order_id=oid,
        exchange=order_book.exchange,
        symbol=order_book.symbol,
        side=side_enum,
        order_type=type_enum,
        requested_quantity=target_qty,
        executed_quantity=exec_qty,
        unfilled_quantity=unfilled_qty,
        fill_rate=fill_rate,
        is_partial_fill=is_partial,
        best_available_price=best_top,
        benchmark_price=bench,
        mid_price_at_snapshot=mid_px,
        average_execution_price=avg_exec,
        gross_notional=gross_notional,
        fees=fees,
        fee_rate=fee_dec,
        spread_cost=spread_cost,
        book_walking_cost=book_walking_cost,
        slippage_dollars=slippage_dollars,
        slippage_bps=slippage_bps,
        total_cost=total_cost,
        net_proceeds=net_proceeds,
        all_in_cost_bps=all_in_cost_bps,
        fills=fills,
        notes=notes,
        data_source=order_book.data_source,
    )


def simulate_from_order_model(order_book: OrderBook, order: SimulatedOrder) -> ExecutionResult:
    """Adapter taking a validated SimulatedOrder model."""
    return simulate_order_execution(
        order_book=order_book,
        side=order.side,
        requested_quantity=order.requested_quantity,
        requested_notional=order.requested_notional,
        order_type=order.order_type,
        limit_price=order.limit_price,
        fee_rate=order.fee_rate,
        benchmark_price=order.benchmark_price,
        benchmark_type=order.benchmark_type,
        order_id=order.order_id,
        execution_delay_ms=order.execution_delay_ms,
    )


def compare_exchange_execution(
    order_books: dict[str, OrderBook],
    side: OrderSide | str,
    requested_quantity: Decimal | float | str,
    order_type: OrderType | str = OrderType.MARKET,
    limit_price: Decimal | float | str | None = None,
    fee_overrides: dict[str, Decimal | float] | None = None,
) -> pd.DataFrame:
    """Simulate the same order across venues and rank full fills ahead of partial fills.

    Buy orders: minimize total_cost (all-in purchase cost).
    Sell orders: maximize net_proceeds.
    """
    side_enum = OrderSide(side) if not isinstance(side, OrderSide) else side
    req_qty = to_decimal(requested_quantity)
    rows: list[dict[str, Any]] = []

    for ex_id, ob in order_books.items():
        if fee_overrides and ex_id in fee_overrides:
            fee_rate = to_decimal(fee_overrides[ex_id])
        else:
            fee_rate = DEFAULT_EXCHANGE_FEES.get(ex_id, {}).get("taker", Decimal("0.0010"))

        res = simulate_order_execution(
            order_book=ob,
            side=side_enum,
            requested_quantity=req_qty,
            order_type=order_type,
            limit_price=limit_price,
            fee_rate=fee_rate,
        )
        spread_bps = (
            float((ob.best_ask - ob.best_bid) / ob.mid_price * Decimal("10000"))
            if ob.best_bid and ob.best_ask and ob.mid_price
            else None
        )
        rows.append(
            {
                "exchange": ex_id,
                "symbol": ob.symbol,
                "side": side_enum.value,
                "best_bid": float(ob.best_bid) if ob.best_bid else None,
                "best_ask": float(ob.best_ask) if ob.best_ask else None,
                "spread_bps": round(spread_bps, 3) if spread_bps is not None else None,
                "requested_qty": float(res.requested_quantity),
                "filled_qty": float(res.executed_quantity),
                "unfilled_qty": float(res.unfilled_quantity),
                "fill_pct": round(float(res.fill_rate * Decimal("100")), 2),
                "is_full_fill": not res.is_partial_fill,
                "avg_exec_price": float(res.average_execution_price)
                if res.average_execution_price is not None
                else None,
                "fee_rate_bps": round(float(fee_rate * Decimal("10000")), 2),
                "fees_usd": float(res.fees),
                "slippage_bps": round(float(res.slippage_bps), 3),
                "total_cost_usd": float(res.total_cost),
                "net_proceeds_usd": float(res.net_proceeds)
                if res.net_proceeds is not None
                else None,
                "all_in_cost_bps": round(float(res.all_in_cost_bps), 3),
                "latency_ms": ob.latency_ms,
                "data_source": ob.data_source.value,
                "quality_status": ob.data_quality_status.value,
            }
        )

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    # Rank FULL fills strictly ahead of PARTIAL fills
    if side_enum == OrderSide.BUY:
        df = df.sort_values(
            by=["is_full_fill", "total_cost_usd", "fill_pct"],
            ascending=[False, True, False],
            na_position="last",
        ).reset_index(drop=True)
    else:
        df = df.sort_values(
            by=["is_full_fill", "net_proceeds_usd", "fill_pct"],
            ascending=[False, False, False],
            na_position="last",
        ).reset_index(drop=True)

    df.insert(0, "rank", range(1, len(df) + 1))

    # Explain ranking vs runner-up or best full fill
    explanations: list[str] = []
    best_row = df.iloc[0]
    for _, r in df.iterrows():
        if r["rank"] == 1:
            explanations.append(
                "Optimal full fill (lowest all-in buy cost)"
                if side_enum == OrderSide.BUY and r["is_full_fill"]
                else (
                    "Optimal full fill (highest net sell proceeds)"
                    if r["is_full_fill"]
                    else "Best partial fill (no venue had full liquidity)"
                )
            )
        elif not r["is_full_fill"] and best_row["is_full_fill"]:
            explanations.append(
                f"Ranked below full fills: only {r['fill_pct']:.1f}% executable on snapshot"
            )
        else:
            if side_enum == OrderSide.BUY:
                diff = r["total_cost_usd"] - best_row["total_cost_usd"]
                explanations.append(f"${diff:,.2f} more expensive than {best_row['exchange']}")
            else:
                diff = best_row["net_proceeds_usd"] - r["net_proceeds_usd"]
                explanations.append(f"${diff:,.2f} less net proceeds than {best_row['exchange']}")
    df["ranking_reason"] = explanations
    return df


def compute_size_impact_curve(
    order_book: OrderBook,
    side: OrderSide | str,
    sizes: list[float],
    fee_rate: Decimal | float = Decimal("0.0010"),
) -> pd.DataFrame:
    """Evaluate slippage and fill rate across a range of order sizes."""
    rows = []
    for sz in sizes:
        res = simulate_order_execution(order_book, side, requested_quantity=sz, fee_rate=fee_rate)
        rows.append(
            {
                "order_size": sz,
                "filled_qty": float(res.executed_quantity),
                "fill_pct": float(res.fill_rate * Decimal("100")),
                "avg_exec_price": float(res.average_execution_price)
                if res.average_execution_price is not None
                else None,
                "slippage_bps": float(res.slippage_bps),
                "fees_usd": float(res.fees),
                "all_in_cost_bps": float(res.all_in_cost_bps),
            }
        )
    return pd.DataFrame(rows)
