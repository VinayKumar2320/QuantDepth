"""Greedy fee-adjusted Smart Order Routing (SOR) simulator (read-only snapshot model)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from src.config import DEFAULT_EXCHANGE_FEES
from src.execution.simulator import simulate_order_execution
from src.models import DataQualityStatus, OrderBook, OrderSide
from src.utils import split_symbol, to_decimal


@dataclass
class _EffectiveLevel:
    exchange: str
    raw_price: Decimal
    effective_price: Decimal
    quantity: Decimal
    fee_rate: Decimal


def simulate_smart_order_routing(
    order_books: dict[str, OrderBook],
    side: OrderSide | str,
    requested_quantity: Decimal | float | str,
    fee_overrides: dict[str, Decimal | float] | None = None,
    max_per_exchange: dict[str, Decimal | float] | None = None,
    min_order_size: Decimal | float = Decimal("0"),
    exclude_stale_or_crossed: bool = True,
    target_quote_currency: str | None = None,
) -> dict[str, Any]:
    """Compare single-venue execution, equal-split execution, and greedy fee-adjusted SOR.

    NOTE: Snapshot-based theoretical simulation only. Does not guarantee live fill execution
    or claim arbitrage profitability.
    """
    side_enum = OrderSide(side) if not isinstance(side, OrderSide) else side
    req_qty = to_decimal(requested_quantity)
    if req_qty <= 0:
        raise ValueError("requested_quantity must be positive")
    min_sz = to_decimal(min_order_size)

    eligible_books: dict[str, OrderBook] = {}
    excluded: dict[str, str] = {}
    for ex_id, ob in order_books.items():
        if exclude_stale_or_crossed and ob.data_quality_status in (
            DataQualityStatus.STALE,
            DataQualityStatus.CROSSED,
            DataQualityStatus.INVALID,
            DataQualityStatus.MISSING,
        ):
            excluded[ex_id] = f"Excluded due to quality status={ob.data_quality_status.value}"
            continue
        if target_quote_currency:
            _, q_curr = split_symbol(ob.symbol)
            if q_curr != target_quote_currency.upper():
                excluded[ex_id] = f"Quote currency mismatch ({q_curr} != {target_quote_currency.upper()})"
                continue
        eligible_books[ex_id] = ob

    def _fee(ex_id: str) -> Decimal:
        if fee_overrides and ex_id in fee_overrides:
            return to_decimal(fee_overrides[ex_id])
        return DEFAULT_EXCHANGE_FEES.get(ex_id, {}).get("taker", Decimal("0.0010"))

    # 1. Single-venue baseline (best full fill, else highest fill)
    single_results = {}
    for ex_id, ob in eligible_books.items():
        res = simulate_order_execution(ob, side_enum, requested_quantity=req_qty, fee_rate=_fee(ex_id))
        single_results[ex_id] = res

    best_single_ex: str | None = None
    best_single_res = None
    if single_results:
        if side_enum == OrderSide.BUY:
            best_single_ex, best_single_res = min(
                single_results.items(),
                key=lambda kv: (kv[1].is_partial_fill, kv[1].total_cost),
            )
        else:
            best_single_ex, best_single_res = min(
                single_results.items(),
                key=lambda kv: (kv[1].is_partial_fill, -(kv[1].net_proceeds or Decimal("0"))),
            )

    # 2. Equal-split baseline across eligible venues
    equal_alloc: dict[str, dict[str, float]] = {}
    eq_exec_qty = Decimal("0")
    eq_gross = Decimal("0")
    eq_fees = Decimal("0")
    if eligible_books:
        split_qty = req_qty / Decimal(len(eligible_books))
        for ex_id, ob in eligible_books.items():
            res = simulate_order_execution(ob, side_enum, requested_quantity=split_qty, fee_rate=_fee(ex_id))
            eq_exec_qty += res.executed_quantity
            eq_gross += res.gross_notional
            eq_fees += res.fees
            equal_alloc[ex_id] = {
                "allocated_qty": float(res.executed_quantity),
                "gross_notional": float(res.gross_notional),
                "fees": float(res.fees),
                "avg_price": float(res.average_execution_price) if res.average_execution_price else 0.0,
            }

    # 3. Greedy fee-adjusted SOR
    pool: list[_EffectiveLevel] = []
    remaining_cap: dict[str, Decimal] = {}
    for ex_id, ob in eligible_books.items():
        fee = _fee(ex_id)
        remaining_cap[ex_id] = (
            to_decimal(max_per_exchange[ex_id])
            if max_per_exchange and ex_id in max_per_exchange
            else req_qty
        )
        levels = ob.asks if side_enum == OrderSide.BUY else ob.bids
        for lvl in levels:
            eff_px = (
                lvl.price * (Decimal("1") + fee)
                if side_enum == OrderSide.BUY
                else lvl.price * (Decimal("1") - fee)
            )
            pool.append(
                _EffectiveLevel(
                    exchange=ex_id,
                    raw_price=lvl.price,
                    effective_price=eff_px,
                    quantity=lvl.quantity,
                    fee_rate=fee,
                )
            )

    pool.sort(key=lambda x: x.effective_price, reverse=(side_enum == OrderSide.SELL))

    rem = req_qty
    by_ex: dict[str, dict[str, Decimal]] = {
        ex_id: {"qty": Decimal("0"), "gross": Decimal("0"), "fees": Decimal("0")}
        for ex_id in eligible_books
    }
    for lvl in pool:
        if rem <= 0:
            break
        cap = remaining_cap[lvl.exchange]
        if cap <= 0:
            continue
        take = min(rem, lvl.quantity, cap)
        if take <= 0:
            continue
        notional = take * lvl.raw_price
        fee_amt = notional * lvl.fee_rate
        by_ex[lvl.exchange]["qty"] += take
        by_ex[lvl.exchange]["gross"] += notional
        by_ex[lvl.exchange]["fees"] += fee_amt
        remaining_cap[lvl.exchange] -= take
        rem -= take

    # Drop venues below minimum order size
    for ex_id in list(by_ex.keys()):
        if Decimal("0") < by_ex[ex_id]["qty"] < min_sz:
            by_ex[ex_id] = {"qty": Decimal("0"), "gross": Decimal("0"), "fees": Decimal("0")}

    sor_exec_qty = sum((v["qty"] for v in by_ex.values()), Decimal("0"))
    sor_gross = sum((v["gross"] for v in by_ex.values()), Decimal("0"))
    sor_fees = sum((v["fees"] for v in by_ex.values()), Decimal("0"))
    sor_unfilled = max(Decimal("0"), req_qty - sor_exec_qty)
    sor_avg_px = (sor_gross / sor_exec_qty) if sor_exec_qty > 0 else Decimal("0")
    sor_total = (sor_gross + sor_fees) if side_enum == OrderSide.BUY else (sor_gross - sor_fees)

    eq_avg_px = (eq_gross / eq_exec_qty) if eq_exec_qty > 0 else Decimal("0")
    eq_total = (eq_gross + eq_fees) if side_enum == OrderSide.BUY else (eq_gross - eq_fees)

    single_total = (
        float(best_single_res.total_cost)
        if best_single_res and side_enum == OrderSide.BUY
        else (float(best_single_res.net_proceeds or 0) if best_single_res else 0.0)
    )

    savings_vs_single = (
        (single_total - float(sor_total))
        if side_enum == OrderSide.BUY
        else (float(sor_total) - single_total)
    )
    # Only claim apples-to-apples savings if fill quantities match closely
    comparable = (
        best_single_res is not None
        and abs(float(best_single_res.executed_quantity) - float(sor_exec_qty)) < 1e-6
        and single_total > 0
    )
    savings_bps = (savings_vs_single / single_total * 10000.0) if comparable else 0.0

    allocations = [
        {
            "exchange": ex_id,
            "filled_qty": float(v["qty"]),
            "share_pct": round(float(v["qty"] / sor_exec_qty * Decimal("100")), 2)
            if sor_exec_qty > 0
            else 0.0,
            "avg_price": float(v["gross"] / v["qty"]) if v["qty"] > 0 else 0.0,
            "gross_notional": float(v["gross"]),
            "fees": float(v["fees"]),
            "all_in_value": float(v["gross"] + v["fees"])
            if side_enum == OrderSide.BUY
            else float(v["gross"] - v["fees"]),
        }
        for ex_id, v in by_ex.items()
        if v["qty"] > 0
    ]

    return {
        "disclaimer": "Theoretical snapshot-based simulation only. Not live execution or guaranteed arbitrage.",
        "side": side_enum.value,
        "requested_quantity": float(req_qty),
        "excluded_exchanges": excluded,
        "sor": {
            "filled_qty": float(sor_exec_qty),
            "unfilled_qty": float(sor_unfilled),
            "avg_price": float(sor_avg_px),
            "gross_notional": float(sor_gross),
            "fees": float(sor_fees),
            "total_cost_or_proceeds": float(sor_total),
            "allocations": allocations,
        },
        "best_single_venue": {
            "exchange": best_single_ex,
            "filled_qty": float(best_single_res.executed_quantity) if best_single_res else 0.0,
            "unfilled_qty": float(best_single_res.unfilled_quantity) if best_single_res else float(req_qty),
            "avg_price": float(best_single_res.average_execution_price or 0) if best_single_res else 0.0,
            "fees": float(best_single_res.fees) if best_single_res else 0.0,
            "total_cost_or_proceeds": single_total,
        },
        "equal_split": {
            "filled_qty": float(eq_exec_qty),
            "unfilled_qty": float(max(Decimal("0"), req_qty - eq_exec_qty)),
            "avg_price": float(eq_avg_px),
            "fees": float(eq_fees),
            "total_cost_or_proceeds": float(eq_total),
            "allocations": equal_alloc,
        },
        "savings_vs_best_single_usd": round(savings_vs_single, 2) if comparable else 0.0,
        "savings_vs_best_single_bps": round(savings_bps, 3) if comparable else 0.0,
        "comparable_fill_quantities": comparable,
    }
