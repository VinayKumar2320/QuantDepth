"""Market microstructure and L2 order book liquidity intelligence engine."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pandas as pd

from src.models import OrderBook, OrderBookLevel

DEPTH_WINDOWS_BPS: tuple[int, ...] = (5, 10, 25, 50, 100)


def calculate_spread(best_bid: Decimal, best_ask: Decimal) -> Decimal:
    """Absolute spread = Best Ask - Best Bid."""
    return best_ask - best_bid


def calculate_mid_price(best_bid: Decimal, best_ask: Decimal) -> Decimal:
    """Mid-price = (Best Ask + Best Bid) / 2."""
    return (best_ask + best_bid) / Decimal("2")


def calculate_spread_bps(best_bid: Decimal, best_ask: Decimal) -> Decimal:
    """Relative spread in bps = (Ask - Bid) / Mid * 10,000."""
    mid = calculate_mid_price(best_bid, best_ask)
    if mid <= 0:
        return Decimal("0")
    return calculate_spread(best_bid, best_ask) / mid * Decimal("10000")


def calculate_imbalance(bid_vol: Decimal, ask_vol: Decimal) -> Decimal:
    """Order book imbalance = (Bid - Ask) / (Bid + Ask)."""
    denom = bid_vol + ask_vol
    if denom <= 0:
        return Decimal("0")
    return (bid_vol - ask_vol) / denom


def _depth_within_bps(
    levels: list[OrderBookLevel], reference_price: Decimal, window_bps: int, side: str
) -> tuple[Decimal, Decimal]:
    """Return (base_quantity, quote_notional) within window_bps of reference_price."""
    if reference_price <= 0 or not levels:
        return Decimal("0"), Decimal("0")
    frac = Decimal(window_bps) / Decimal("10000")
    if side == "bid":
        lower_bound = reference_price * (Decimal("1") - frac)
        matched = [lvl for lvl in levels if lvl.price >= lower_bound]
    else:
        upper_bound = reference_price * (Decimal("1") + frac)
        matched = [lvl for lvl in levels if lvl.price <= upper_bound]
    qty = sum((lvl.quantity for lvl in matched), Decimal("0"))
    notional = sum((lvl.price * lvl.quantity for lvl in matched), Decimal("0"))
    return qty, notional


def analyze_order_book(
    order_book: OrderBook,
    reference_price: Decimal | None = None,
    windows_bps: tuple[int, ...] = DEPTH_WINDOWS_BPS,
) -> dict[str, Any]:
    """Compute comprehensive liquidity and microstructure metrics from an L2 snapshot."""
    if not order_book.bids or not order_book.asks:
        return {
            "exchange": order_book.exchange,
            "symbol": order_book.symbol,
            "quality_status": order_book.data_quality_status.value,
            "data_source": order_book.data_source.value,
            "best_bid": None,
            "best_ask": None,
            "mid_price": None,
            "spread": None,
            "spread_bps": None,
            "top_bid_qty": 0.0,
            "top_ask_qty": 0.0,
            "top_bid_usd": 0.0,
            "top_ask_usd": 0.0,
            "imbalance_top": 0.0,
            "imbalance_10bps": 0.0,
            "depth_windows": {},
        }

    best_bid = order_book.bids[0].price
    best_ask = order_book.asks[0].price
    mid = calculate_mid_price(best_bid, best_ask)
    ref = reference_price if reference_price is not None and reference_price > 0 else mid
    spread = calculate_spread(best_bid, best_ask)
    spread_bps = calculate_spread_bps(best_bid, best_ask)

    top_bid_qty = order_book.bids[0].quantity
    top_ask_qty = order_book.asks[0].quantity
    top_bid_usd = best_bid * top_bid_qty
    top_ask_usd = best_ask * top_ask_qty

    depth_windows: dict[int, dict[str, float]] = {}
    flat: dict[str, Any] = {}
    for w in windows_bps:
        bq, bn = _depth_within_bps(order_book.bids, ref, w, "bid")
        aq, an = _depth_within_bps(order_book.asks, ref, w, "ask")
        imb = calculate_imbalance(bq, aq)
        tot_n = bn + an
        asym = (bn - an) / tot_n if tot_n > 0 else Decimal("0")
        depth_windows[w] = {
            "bid_qty": float(bq),
            "ask_qty": float(aq),
            "total_qty": float(bq + aq),
            "bid_usd": float(bn),
            "ask_usd": float(an),
            "total_usd": float(tot_n),
            "imbalance": float(imb),
            "asymmetry": float(asym),
        }
        flat[f"depth_{w}bps_usd"] = float(tot_n)
        flat[f"bid_depth_{w}bps_usd"] = float(bn)
        flat[f"ask_depth_{w}bps_usd"] = float(an)

    total_bid_usd = sum((lvl.price * lvl.quantity for lvl in order_book.bids), Decimal("0"))
    total_ask_usd = sum((lvl.price * lvl.quantity for lvl in order_book.asks), Decimal("0"))
    bid_10_usd = Decimal(str(depth_windows.get(10, {}).get("bid_usd", 0.0)))
    ask_10_usd = Decimal(str(depth_windows.get(10, {}).get("ask_usd", 0.0)))
    conc_bid = float(bid_10_usd / total_bid_usd) if total_bid_usd > 0 else 0.0
    conc_ask = float(ask_10_usd / total_ask_usd) if total_ask_usd > 0 else 0.0

    # Estimate simple price impact (bps) for standard notional sizes
    price_impact_bps: dict[str, float | None] = {}
    for target_usd in (10_000, 50_000, 100_000, 250_000, 500_000):
        price_impact_bps[f"${target_usd:,}"] = _estimate_buy_impact_bps(
            order_book.asks, mid, Decimal(str(target_usd))
        )

    return {
        "exchange": order_book.exchange,
        "symbol": order_book.symbol,
        "snapshot_timestamp": order_book.snapshot_timestamp.isoformat(),
        "latency_ms": order_book.latency_ms,
        "quality_status": order_book.data_quality_status.value,
        "data_source": order_book.data_source.value,
        "best_bid": float(best_bid),
        "best_ask": float(best_ask),
        "mid_price": float(mid),
        "spread": float(spread),
        "spread_bps": float(spread_bps),
        "top_bid_qty": float(top_bid_qty),
        "top_ask_qty": float(top_ask_qty),
        "top_bid_usd": float(top_bid_usd),
        "top_ask_usd": float(top_ask_usd),
        "total_bid_usd": float(total_bid_usd),
        "total_ask_usd": float(total_ask_usd),
        "imbalance_top": float(calculate_imbalance(top_bid_qty, top_ask_qty)),
        "imbalance_10bps": float(depth_windows.get(10, {}).get("imbalance", 0.0)),
        "liquidity_concentration_10bps": round((conc_bid + conc_ask) / 2.0, 4),
        "depth_windows": depth_windows,
        "price_impact_buy_bps": price_impact_bps,
        **flat,
    }


def _estimate_buy_impact_bps(
    asks: list[OrderBookLevel], mid: Decimal, target_notional: Decimal
) -> float | None:
    remaining = target_notional
    qty_sum = Decimal("0")
    cost_sum = Decimal("0")
    for lvl in asks:
        lvl_notional = lvl.price * lvl.quantity
        take_notional = min(remaining, lvl_notional)
        take_qty = take_notional / lvl.price
        qty_sum += take_qty
        cost_sum += take_notional
        remaining -= take_notional
        if remaining <= Decimal("0.0001"):
            break
    if remaining > Decimal("0.01") or qty_sum <= 0 or mid <= 0:
        return None
    avg_px = cost_sum / qty_sum
    return round(float((avg_px - mid) / mid * Decimal("10000")), 3)


def build_depth_curve_df(order_book: OrderBook) -> pd.DataFrame:
    """Return a tidy DataFrame with cumulative bid and ask depth for plotting."""
    rows: list[dict[str, Any]] = []
    mid = float(order_book.mid_price) if order_book.mid_price else None
    cum_bid_q = 0.0
    cum_bid_n = 0.0
    for lvl in order_book.bids:
        p, q = float(lvl.price), float(lvl.quantity)
        cum_bid_q += q
        cum_bid_n += p * q
        rows.append(
            {
                "side": "bid",
                "price": p,
                "quantity": q,
                "notional": p * q,
                "cum_qty": cum_bid_q,
                "cum_notional": cum_bid_n,
                "dist_bps": ((mid - p) / mid * 10000.0) if mid else 0.0,
            }
        )
    cum_ask_q = 0.0
    cum_ask_n = 0.0
    for lvl in order_book.asks:
        p, q = float(lvl.price), float(lvl.quantity)
        cum_ask_q += q
        cum_ask_n += p * q
        rows.append(
            {
                "side": "ask",
                "price": p,
                "quantity": q,
                "notional": p * q,
                "cum_qty": cum_ask_q,
                "cum_notional": cum_ask_n,
                "dist_bps": ((p - mid) / mid * 10000.0) if mid else 0.0,
            }
        )
    return pd.DataFrame(rows)


def compare_liquidity(order_books: dict[str, OrderBook]) -> pd.DataFrame:
    """Compare key liquidity and spread metrics across multiple exchanges."""
    rows = []
    for ex_id, ob in order_books.items():
        m = analyze_order_book(ob)
        rows.append(
            {
                "exchange": ex_id,
                "symbol": m["symbol"],
                "best_bid": m["best_bid"],
                "best_ask": m["best_ask"],
                "mid_price": m["mid_price"],
                "spread": m["spread"],
                "spread_bps": m["spread_bps"],
                "depth_5bps_usd": m.get("depth_5bps_usd", 0.0),
                "depth_10bps_usd": m.get("depth_10bps_usd", 0.0),
                "depth_25bps_usd": m.get("depth_25bps_usd", 0.0),
                "depth_50bps_usd": m.get("depth_50bps_usd", 0.0),
                "depth_100bps_usd": m.get("depth_100bps_usd", 0.0),
                "imbalance_10bps": m["imbalance_10bps"],
                "latency_ms": m.get("latency_ms"),
                "data_source": m["data_source"],
                "quality_status": m["quality_status"],
            }
        )
    df = pd.DataFrame(rows)
    if not df.empty and "spread_bps" in df.columns:
        df = df.sort_values("spread_bps", na_position="last").reset_index(drop=True)
    return df
