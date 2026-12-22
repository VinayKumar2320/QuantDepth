"""Simulated portfolio accounting engine (weighted average cost basis)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pandas as pd

from src.models import PortfolioPosition
from src.utils import quantize_dec, to_decimal


class PortfolioLedger:
    """Tracks simulated positions using weighted average cost basis."""

    def __init__(self, positions: list[PortfolioPosition] | None = None) -> None:
        self.positions: list[PortfolioPosition] = list(positions) if positions else []

    def apply_trade(
        self,
        asset: str,
        exchange: str,
        side: str,
        quantity: Decimal | float | str,
        price: Decimal | float | str,
        fee: Decimal | float | str = Decimal("0"),
        quote_currency: str = "USD",
    ) -> dict[str, Any]:
        """Apply a simulated fill using weighted average cost accounting."""
        asset_u = asset.upper()
        ex_l = exchange.lower()
        side_l = side.lower()
        qty = to_decimal(quantity)
        px = to_decimal(price)
        fee_d = to_decimal(fee)
        if qty <= 0 or px <= 0:
            raise ValueError("Trade quantity and price must be positive")
        if side_l not in ("buy", "sell"):
            raise ValueError("side must be 'buy' or 'sell'")

        existing = next(
            (p for p in self.positions if p.asset == asset_u and p.exchange == ex_l),
            None,
        )
        realized = Decimal("0")

        if existing is None:
            direction = "long" if side_l == "buy" else "short"
            pos = PortfolioPosition(
                position_id=f"POS-{len(self.positions) + 1:03d}",
                asset=asset_u,
                exchange=ex_l,
                direction=direction,  # type: ignore[arg-type]
                quantity=qty,
                entry_price=px,
                mark_price=px,
                notional=qty * px,
                exposure=(qty * px) if direction == "long" else -(qty * px),
                realized_pnl=Decimal("0"),
                unrealized_pnl=Decimal("0"),
                total_pnl=-fee_d,
                fees_paid=fee_d,
                quote_currency=quote_currency,
                is_simulated=True,
            )
            self.positions.append(pos)
            return {"action": "opened", "realized_pnl": float(realized), "position": pos}

        is_same_dir = (existing.direction == "long" and side_l == "buy") or (
            existing.direction == "short" and side_l == "sell"
        )
        if is_same_dir:
            new_qty = existing.quantity + qty
            new_entry = (existing.entry_price * existing.quantity + px * qty) / new_qty
            existing.quantity = new_qty
            existing.entry_price = quantize_dec(new_entry, 6)
            existing.fees_paid += fee_d
            existing.mark_price = existing.mark_price or px
            action = "increased"
        else:
            close_qty = min(existing.quantity, qty)
            if existing.direction == "long":
                realized = (px - existing.entry_price) * close_qty
            else:
                realized = (existing.entry_price - px) * close_qty
            existing.realized_pnl += realized
            existing.fees_paid += fee_d
            leftover = qty - close_qty
            if leftover == 0 and existing.quantity == close_qty:
                self.positions.remove(existing)
                action = "closed"
                return {"action": action, "realized_pnl": float(realized), "position": existing}
            elif leftover > 0:
                existing.direction = "long" if side_l == "buy" else "short"
                existing.quantity = leftover
                existing.entry_price = px
                action = "flipped"
            else:
                existing.quantity -= close_qty
                action = "reduced"

        return {"action": action, "realized_pnl": float(realized), "position": existing}

    def mark_to_market(self, mark_prices: dict[str, Decimal | float]) -> None:
        """Update mark prices, notional, exposure, and unrealized P&L."""
        for p in self.positions:
            mp_raw = mark_prices.get(p.asset) or mark_prices.get(f"{p.asset}/{p.quote_currency}")
            if mp_raw is None:
                p.mark_price = None
                p.notional = Decimal("0")
                p.exposure = Decimal("0")
                p.unrealized_pnl = Decimal("0")
                p.total_pnl = p.realized_pnl - p.fees_paid
                continue
            mp = to_decimal(mp_raw)
            p.mark_price = mp
            p.notional = quantize_dec(p.quantity * mp, 2)
            p.exposure = p.notional if p.direction == "long" else -p.notional
            upnl = (
                (mp - p.entry_price) * p.quantity
                if p.direction == "long"
                else (p.entry_price - mp) * p.quantity
            )
            p.unrealized_pnl = quantize_dec(upnl, 2)
            p.total_pnl = quantize_dec(p.realized_pnl + p.unrealized_pnl - p.fees_paid, 2)

    def summarize(self, mark_prices: dict[str, Decimal | float] | None = None) -> dict[str, Any]:
        if mark_prices:
            self.mark_to_market(mark_prices)
        gross = sum((abs(p.exposure) for p in self.positions), Decimal("0"))
        net = sum((p.exposure for p in self.positions), Decimal("0"))
        realized = sum((p.realized_pnl for p in self.positions), Decimal("0"))
        unrealized = sum((p.unrealized_pnl for p in self.positions), Decimal("0"))
        fees = sum((p.fees_paid for p in self.positions), Decimal("0"))
        total_pnl = realized + unrealized - fees

        rows = []
        for p in self.positions:
            weight = float(abs(p.exposure) / gross) if gross > 0 else 0.0
            rows.append(
                {
                    "position_id": p.position_id,
                    "asset": p.asset,
                    "exchange": p.exchange,
                    "direction": p.direction,
                    "quantity": float(p.quantity),
                    "entry_price": float(p.entry_price),
                    "mark_price": float(p.mark_price) if p.mark_price is not None else None,
                    "notional_usd": float(p.notional),
                    "exposure_usd": float(p.exposure),
                    "weight_pct": round(weight * 100.0, 2),
                    "realized_pnl": float(p.realized_pnl),
                    "unrealized_pnl": float(p.unrealized_pnl),
                    "fees_paid": float(p.fees_paid),
                    "total_pnl": float(p.total_pnl),
                }
            )
        df = pd.DataFrame(rows)
        by_asset = (
            df.groupby("asset", as_index=False)["exposure_usd"].sum()
            if not df.empty
            else pd.DataFrame(columns=["asset", "exposure_usd"])
        )
        by_exchange = (
            df.groupby("exchange", as_index=False)["exposure_usd"].sum()
            if not df.empty
            else pd.DataFrame(columns=["exchange", "exposure_usd"])
        )
        hhi = float(sum((abs(r["exposure_usd"]) / float(gross)) ** 2 for r in rows)) if gross > 0 else 0.0
        return {
            "positions_df": df,
            "gross_exposure_usd": float(gross),
            "net_exposure_usd": float(net),
            "realized_pnl_usd": float(realized),
            "unrealized_pnl_usd": float(unrealized),
            "fees_paid_usd": float(fees),
            "total_pnl_usd": float(total_pnl),
            "concentration_hhi": round(hhi, 4),
            "by_asset": by_asset,
            "by_exchange": by_exchange,
            "is_simulated": True,
        }


def import_trades_csv(df: pd.DataFrame) -> PortfolioLedger:
    """Build a PortfolioLedger from a trade CSV with [asset, exchange, side, quantity, price, fee?]."""
    required = {"asset", "exchange", "side", "quantity", "price"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Trades CSV missing required columns: {sorted(missing)}")
    ledger = PortfolioLedger()
    for r in df.itertuples(index=False):
        fee = getattr(r, "fee", 0.0) if hasattr(r, "fee") else 0.0
        ledger.apply_trade(
            asset=str(r.asset),
            exchange=str(r.exchange),
            side=str(r.side),
            quantity=r.quantity,
            price=r.price,
            fee=fee,
        )
    return ledger
