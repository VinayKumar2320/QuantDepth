"""Deterministic offline demonstration dataset generator (explicitly labeled synthetic)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

from src.models import (
    DataSource,
    MarketQuote,
    MarketTrade,
    OrderBook,
    OrderBookLevel,
    PortfolioPosition,
)
from src.utils import quantize_dec

DEMO_EXCHANGES = {
    "demo_alpha": {
        "display_name": "Demo Alpha Venue (Synthetic)",
        "spread_bps": 2.0,
        "depth_scale": 1.4,
        "price_offset_bps": 0.0,
        "maker_fee": Decimal("0.0008"),
        "taker_fee": Decimal("0.0010"),
        "latency_ms": 28.0,
    },
    "demo_beta": {
        "display_name": "Demo Beta Venue (Synthetic)",
        "spread_bps": 3.5,
        "depth_scale": 0.9,
        "price_offset_bps": -1.5,
        "maker_fee": Decimal("0.0010"),
        "taker_fee": Decimal("0.0015"),
        "latency_ms": 42.0,
    },
    "demo_gamma": {
        "display_name": "Demo Gamma Venue (Synthetic)",
        "spread_bps": 6.0,
        "depth_scale": 0.55,
        "price_offset_bps": 2.0,
        "maker_fee": Decimal("0.0005"),
        "taker_fee": Decimal("0.0020"),
        "latency_ms": 65.0,
    },
}

BASE_PRICES = {
    "BTC/USD": 96500.0,
    "ETH/USD": 3420.0,
    "SOL/USD": 218.5,
    "XRP/USD": 2.42,
    "ADA/USD": 0.98,
    "DOGE/USD": 0.36,
    "BTC/USDT": 96545.0,
    "ETH/USDT": 3422.5,
    "SOL/USDT": 218.65,
}

BASE_LEVEL_QTY = {
    "BTC": 0.85,
    "ETH": 14.0,
    "SOL": 180.0,
    "XRP": 18000.0,
    "ADA": 42000.0,
    "DOGE": 120000.0,
}


def _seed_for(*parts: str) -> int:
    h = 42
    for p in parts:
        for ch in p:
            h = (h * 31 + ord(ch)) % (2**31 - 1)
    return h


def generate_demo_order_book(
    exchange: str = "demo_alpha",
    symbol: str = "BTC/USD",
    levels: int = 40,
    snapshot_ts: datetime | None = None,
) -> OrderBook:
    """Generate a deterministic, realistic L2 order book for offline demo."""
    cfg = DEMO_EXCHANGES.get(exchange, DEMO_EXCHANGES["demo_alpha"])
    base_asset = symbol.split("/")[0]
    base_price = BASE_PRICES.get(symbol, 100.0)
    rng = np.random.default_rng(_seed_for(exchange, symbol, "orderbook"))

    venue_mid = base_price * (1.0 + cfg["price_offset_bps"] / 10000.0)
    half_spread = venue_mid * (cfg["spread_bps"] / 2.0) / 10000.0
    step_bps = 1.6 if base_asset in ("BTC", "ETH") else 2.5
    base_qty = BASE_LEVEL_QTY.get(base_asset, 10.0) * cfg["depth_scale"]

    price_dec = 2 if base_price >= 10 else (4 if base_price >= 0.5 else 5)
    qty_dec = 4 if base_asset in ("BTC", "ETH") else 2

    bids: list[OrderBookLevel] = []
    asks: list[OrderBookLevel] = []
    for i in range(levels):
        dist = i * step_bps / 10000.0
        bid_p = quantize_dec(Decimal(str((venue_mid - half_spread) * (1.0 - dist))), price_dec)
        ask_p = quantize_dec(Decimal(str((venue_mid + half_spread) * (1.0 + dist))), price_dec)
        size_mult = (1.0 + 0.08 * i) * float(rng.uniform(0.55, 1.55))
        bid_q = max(quantize_dec(Decimal(str(base_qty * size_mult)), qty_dec), Decimal("0.0001"))
        ask_q = max(
            quantize_dec(
                Decimal(str(base_qty * size_mult * float(rng.uniform(0.85, 1.15)))), qty_dec
            ),
            Decimal("0.0001"),
        )
        bids.append(OrderBookLevel(price=bid_p, quantity=bid_q, side="bid"))
        asks.append(OrderBookLevel(price=ask_p, quantity=ask_q, side="ask"))

    ts = snapshot_ts or datetime.now(UTC)
    return OrderBook(
        exchange=exchange,
        symbol=symbol,
        bids=bids,
        asks=asks,
        snapshot_timestamp=ts,
        local_receipt_timestamp=ts,
        data_source=DataSource.SYNTHETIC,
        latency_ms=cfg["latency_ms"],
    )


def generate_demo_quote(
    exchange: str = "demo_alpha",
    symbol: str = "BTC/USD",
    snapshot_ts: datetime | None = None,
) -> MarketQuote:
    ob = generate_demo_order_book(exchange, symbol, levels=5, snapshot_ts=snapshot_ts)
    assert ob.best_bid and ob.best_ask and ob.mid_price
    rng = np.random.default_rng(_seed_for(exchange, symbol, "quote"))
    base_vol = {"BTC": 14500.0, "ETH": 98000.0, "SOL": 1250000.0}.get(symbol.split("/")[0], 2500000.0)
    scale = DEMO_EXCHANGES.get(exchange, DEMO_EXCHANGES["demo_alpha"])["depth_scale"]
    return MarketQuote(
        exchange=exchange,
        symbol=symbol,
        best_bid=ob.best_bid,
        best_ask=ob.best_ask,
        mid_price=ob.mid_price,
        last_price=ob.mid_price,
        volume_24h=quantize_dec(Decimal(str(base_vol * scale * float(rng.uniform(0.9, 1.1)))), 2),
        change_24h_pct=quantize_dec(Decimal(str(float(rng.uniform(-3.8, 5.2)))), 2),
        exchange_timestamp=ob.snapshot_timestamp,
        local_receipt_timestamp=ob.local_receipt_timestamp,
        latency_ms=ob.latency_ms,
        data_source=DataSource.SYNTHETIC,
        freshness_seconds=0.0,
        is_stale=False,
    )


def generate_demo_trades(
    exchange: str = "demo_alpha", symbol: str = "BTC/USD", limit: int = 50
) -> list[MarketTrade]:
    ob = generate_demo_order_book(exchange, symbol, levels=5)
    mid = float(ob.mid_price or Decimal("100"))
    rng = np.random.default_rng(_seed_for(exchange, symbol, "trades"))
    base_asset = symbol.split("/")[0]
    base_qty = BASE_LEVEL_QTY.get(base_asset, 10.0) * 0.25
    now = datetime.now(UTC)
    trades: list[MarketTrade] = []
    for i in range(limit):
        px = mid * (1.0 + float(rng.normal(0, 0.0004)))
        qty = max(0.001, base_qty * float(rng.lognormal(0.0, 0.6)))
        side = "buy" if rng.random() > 0.48 else "sell"
        trades.append(
            MarketTrade(
                trade_id=f"{exchange}-{base_asset}-{1000 + i}",
                exchange=exchange,
                symbol=symbol,
                price=quantize_dec(Decimal(str(px)), 2 if mid >= 10 else 4),
                quantity=quantize_dec(Decimal(str(qty)), 4),
                side=side,
                timestamp=now - timedelta(seconds=(limit - i) * 7),
                data_source=DataSource.SYNTHETIC,
            )
        )
    return trades


def generate_demo_candles(
    symbol: str = "BTC/USD",
    exchange: str = "demo_alpha",
    interval: str = "1h",
    num_bars: int = 720,
    seed: int | None = None,
) -> pd.DataFrame:
    """Generate deterministic regime-switching OHLCV history (with trend + volatility clusters)."""
    s = seed if seed is not None else _seed_for(exchange, symbol, interval, "candles")
    rng = np.random.default_rng(s)
    step_map = {"1m": 1, "5m": 5, "15m": 15, "1h": 60, "4h": 240, "1d": 1440}
    step_min = step_map.get(interval, 60)

    end_ts = datetime(2026, 12, 22, 12, 0, 0, tzinfo=UTC)
    timestamps = [end_ts - timedelta(minutes=step_min * (num_bars - 1 - i)) for i in range(num_bars)]

    base_price = BASE_PRICES.get(symbol, 100.0)
    offset = DEMO_EXCHANGES.get(exchange, DEMO_EXCHANGES["demo_alpha"])["price_offset_bps"]
    vol_scale = np.sqrt(step_min / 60.0)
    # Regime-varying drift and volatility
    returns = np.zeros(num_bars)
    regime_len = max(24, num_bars // 6)
    for i in range(1, num_bars):
        block = (i // regime_len) % 4
        if block == 0:
            mu, sigma = 0.00045 * vol_scale, 0.0085 * vol_scale
        elif block == 1:
            mu, sigma = -0.00055 * vol_scale, 0.0155 * vol_scale
        elif block == 2:
            mu, sigma = 0.00005 * vol_scale, 0.0065 * vol_scale
        else:
            mu, sigma = 0.00060 * vol_scale, 0.0110 * vol_scale
        returns[i] = float(rng.normal(mu, sigma))

    log_prices = np.cumsum(returns)
    # Anchor the last bar near base_price
    log_prices = log_prices - log_prices[-1]
    closes = base_price * (1.0 + offset / 10000.0) * np.exp(log_prices)
    opens = np.roll(closes, 1)
    opens[0] = closes[0] * (1.0 - returns[1] if num_bars > 1 else 1.0)
    spread_w = np.abs(rng.normal(0.0035 * vol_scale, 0.002 * vol_scale, num_bars))
    highs = np.maximum(opens, closes) * (1.0 + spread_w)
    lows = np.minimum(opens, closes) * (1.0 - spread_w)

    base_vol = {"BTC": 420.0, "ETH": 3100.0, "SOL": 28000.0}.get(symbol.split("/")[0], 85000.0)
    depth_scale = DEMO_EXCHANGES.get(exchange, DEMO_EXCHANGES["demo_alpha"])["depth_scale"]
    vol_mult = 1.0 + 40.0 * np.abs(returns)
    volumes = base_vol * depth_scale * vol_scale * vol_mult * rng.uniform(0.6, 1.5, num_bars)

    return pd.DataFrame(
        {
            "timestamp": pd.to_datetime(timestamps, utc=True),
            "open": np.round(opens, 4 if base_price < 10 else 2),
            "high": np.round(highs, 4 if base_price < 10 else 2),
            "low": np.round(lows, 4 if base_price < 10 else 2),
            "close": np.round(closes, 4 if base_price < 10 else 2),
            "volume": np.round(volumes, 4),
        }
    )


def generate_demo_portfolio() -> list[PortfolioPosition]:
    """Return a deterministic simulated institutional-style crypto portfolio."""
    items = [
        ("BTC", "demo_alpha", "long", "1.65", "88400.00", "96500.00", "145.86"),
        ("ETH", "demo_beta", "long", "18.5", "3180.00", "3420.00", "88.25"),
        ("SOL", "demo_alpha", "long", "210.0", "192.50", "218.50", "40.43"),
        ("XRP", "demo_gamma", "short", "12000", "2.58", "2.42", "61.92"),
        ("BTC", "demo_beta", "long", "0.55", "93200.00", "96500.00", "76.89"),
    ]
    positions: list[PortfolioPosition] = []
    for i, (asset, exch, direction, qty_s, entry_s, mark_s, fee_s) in enumerate(items, 1):
        qty = Decimal(qty_s)
        entry = Decimal(entry_s)
        mark = Decimal(mark_s)
        fee = Decimal(fee_s)
        notional = qty * mark
        exposure = notional if direction == "long" else -notional
        upnl = (mark - entry) * qty if direction == "long" else (entry - mark) * qty
        positions.append(
            PortfolioPosition(
                position_id=f"POS-{i:03d}",
                asset=asset,
                exchange=exch,
                direction=direction,  # type: ignore[arg-type]
                quantity=qty,
                entry_price=entry,
                mark_price=mark,
                notional=quantize_dec(notional, 2),
                exposure=quantize_dec(exposure, 2),
                realized_pnl=Decimal("0"),
                unrealized_pnl=quantize_dec(upnl, 2),
                total_pnl=quantize_dec(upnl - fee, 2),
                fees_paid=fee,
                quote_currency="USD",
                is_simulated=True,
            )
        )
    return positions


def generate_demo_tca_datasets(
    num_orders: int = 36, seed: int = 2026
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Generate synthetic orders, executions, and market quotes DataFrames for TCA."""
    rng = np.random.default_rng(seed)
    start = datetime(2026, 12, 10, 9, 0, 0, tzinfo=UTC)
    venues = list(DEMO_EXCHANGES.keys())
    assets = ["BTC/USD", "ETH/USD", "SOL/USD"]

    quotes_rows: list[dict] = []
    orders_rows: list[dict] = []
    exec_rows: list[dict] = []

    # Create dense quote timeline (every 5 seconds for 30 min window per order cluster)
    for i in range(num_orders):
        asset = assets[i % len(assets)]
        venue = venues[i % len(venues)]
        cfg = DEMO_EXCHANGES[venue]
        base_px = BASE_PRICES[asset] * float(rng.uniform(0.97, 1.03))
        order_ts = start + timedelta(hours=i * 2)
        side = "buy" if i % 2 == 0 else "sell"

        # Quotes before, at, and after order
        for dt_sec in (-15, -5, 0, 5, 15, 60, 300):
            ts = order_ts + timedelta(seconds=dt_sec)
            drift = float(rng.normal(0, 0.0005)) * (1 if dt_sec != 0 else 0)
            mid = base_px * (1.0 + drift)
            half_sp = mid * (cfg["spread_bps"] * float(rng.uniform(0.8, 1.8)) / 2.0) / 10000.0
            avail_qty = BASE_LEVEL_QTY[asset.split("/")[0]] * cfg["depth_scale"] * float(rng.uniform(1.5, 4.0))
            quotes_rows.append(
                {
                    "timestamp": ts.isoformat(),
                    "exchange": venue,
                    "asset": asset,
                    "bid": round(mid - half_sp, 4 if base_px < 10 else 2),
                    "ask": round(mid + half_sp, 4 if base_px < 10 else 2),
                    "mid_price": round(mid, 4 if base_px < 10 else 2),
                    "available_bid_quantity": round(avail_qty, 4),
                    "available_ask_quantity": round(avail_qty * float(rng.uniform(0.85, 1.15)), 4),
                }
            )

        q0 = quotes_rows[-5]  # dt_sec == 0 quote
        req_qty = round(
            BASE_LEVEL_QTY[asset.split("/")[0]] * float(rng.uniform(0.8, 5.5)), 4
        )
        # Intentionally inject some partial fills and high-latency/high-slippage cases
        is_partial = i % 7 == 0
        is_delayed = i % 6 == 0
        ack_delay_ms = float(rng.uniform(400, 1800)) if is_delayed else float(rng.uniform(25, 180))
        filled_total = req_qty * (float(rng.uniform(0.55, 0.82)) if is_partial else 1.0)
        order_id = f"TCA-ORD-{i + 1:03d}"

        orders_rows.append(
            {
                "order_id": order_id,
                "exchange": venue,
                "asset": asset,
                "side": side,
                "order_type": "market" if i % 4 != 0 else "limit",
                "requested_quantity": round(req_qty, 4),
                "limit_price": round(q0["ask"] * 1.002 if side == "buy" else q0["bid"] * 0.998, 2)
                if i % 4 == 0
                else None,
                "submission_timestamp": order_ts.isoformat(),
                "acknowledgment_timestamp": (order_ts + timedelta(milliseconds=ack_delay_ms)).isoformat(),
                "benchmark_bid": q0["bid"],
                "benchmark_ask": q0["ask"],
                "benchmark_mid_price": q0["mid_price"],
            }
        )

        # Split execution into 1-3 child fills
        n_fills = int(rng.integers(1, 4))
        weights = rng.dirichlet(np.ones(n_fills))
        fee_rate = float(cfg["taker_fee"])
        for j, w in enumerate(weights):
            fill_qty = round(filled_total * float(w), 4)
            if fill_qty <= 0:
                continue
            slip_mult = (0.0008 if is_delayed else 0.00025) * (j + 1)
            fill_px = (
                q0["ask"] * (1.0 + slip_mult * float(rng.uniform(0.5, 1.8)))
                if side == "buy"
                else q0["bid"] * (1.0 - slip_mult * float(rng.uniform(0.5, 1.8)))
            )
            exec_rows.append(
                {
                    "execution_id": f"TCA-FILL-{i + 1:03d}-{j + 1}",
                    "order_id": order_id,
                    "fill_timestamp": (
                        order_ts + timedelta(milliseconds=ack_delay_ms + (j + 1) * float(rng.uniform(40, 260)))
                    ).isoformat(),
                    "fill_price": round(fill_px, 4 if base_px < 10 else 2),
                    "fill_quantity": fill_qty,
                    "fee_amount": round(fill_qty * fill_px * fee_rate, 4),
                    "fee_currency": "USD",
                }
            )

    return pd.DataFrame(orders_rows), pd.DataFrame(exec_rows), pd.DataFrame(quotes_rows)


def generate_demo_anomaly_scenarios() -> dict[str, pd.DataFrame]:
    """Generate the 7 deterministic anomaly demonstration scenarios."""
    base_ts = datetime(2026, 12, 20, 0, 0, 0, tzinfo=UTC)
    n = 120
    rng = np.random.default_rng(777)
    ts = [base_ts + timedelta(minutes=5 * i) for i in range(n)]
    normal_px = 96000.0 + np.cumsum(rng.normal(0, 45.0, n))
    normal_vol = rng.uniform(18.0, 42.0, n)

    def _frame(prices: np.ndarray, vols: np.ndarray, exch: str, timestamps=None, spread_bps=None):
        t = timestamps if timestamps is not None else ts
        sp = spread_bps if spread_bps is not None else np.full(len(t), 2.5)
        df = pd.DataFrame(
            {
                "timestamp": pd.to_datetime(t, utc=True),
                "exchange": exch,
                "asset": "BTC/USD",
                "price": prices,
                "bid": prices * (1 - sp / 20000.0),
                "ask": prices * (1 + sp / 20000.0),
                "volume": vols,
            }
        )
        return df

    # 1. Genuine market-wide price decline (all 3 venues move together with high volume)
    crash_px = normal_px.copy()
    crash_px[80:86] -= np.linspace(1500, 4800, 6)
    crash_px[86:] -= 4200
    crash_vol = normal_vol.copy()
    crash_vol[80:86] *= 4.5
    s1 = pd.concat(
        [
            _frame(crash_px, crash_vol, "demo_alpha"),
            _frame(crash_px * 1.0002, crash_vol * 0.9, "demo_beta"),
            _frame(crash_px * 0.9998, crash_vol * 0.85, "demo_gamma"),
        ],
        ignore_index=True,
    )

    # 2. Isolated single-exchange spike
    spike_px = normal_px.copy()
    spike_px[75] *= 1.085
    s2 = pd.concat(
        [
            _frame(spike_px, normal_vol, "demo_gamma"),
            _frame(normal_px, normal_vol, "demo_alpha"),
            _frame(normal_px * 1.0001, normal_vol, "demo_beta"),
        ],
        ignore_index=True,
    )

    # 3. Missing historical records (gap of 40 minutes)
    gap_df = _frame(normal_px, normal_vol, "demo_alpha")
    s3 = gap_df.drop(index=list(range(50, 58))).reset_index(drop=True)

    # 4. Stale order book (unchanged quotes for 15 consecutive bars)
    stale_px = normal_px.copy()
    stale_px[60:78] = stale_px[59]
    s4 = _frame(stale_px, normal_vol, "demo_beta")

    # 5. Sudden spread widening
    sp5 = np.full(n, 2.5)
    sp5[90:95] = 85.0
    s5 = _frame(normal_px, normal_vol, "demo_gamma", spread_bps=sp5)

    # 6. Duplicate records
    dup_base = _frame(normal_px, normal_vol, "demo_alpha")
    s6 = pd.concat([dup_base, dup_base.iloc[40:44]], ignore_index=True)

    # 7. Invalid negative quantities
    bad_vol = normal_vol.copy()
    bad_vol[30] = -12.5
    bad_vol[31] = 0.0
    s7 = _frame(normal_px, bad_vol, "demo_alpha")

    return {
        "genuine_market_decline": s1,
        "isolated_exchange_spike": s2,
        "missing_records_gap": s3,
        "stale_order_book": s4,
        "sudden_spread_widening": s5,
        "duplicate_trade_records": s6,
        "invalid_negative_quantities": s7,
    }


def save_sample_datasets(sample_dir: Path) -> dict[str, Path]:
    """Write deterministic synthetic CSV sample files to data/sample/."""
    sample_dir.mkdir(parents=True, exist_ok=True)
    orders, execs, quotes = generate_demo_tca_datasets()
    paths = {
        "tca_orders": sample_dir / "synthetic_tca_orders.csv",
        "tca_executions": sample_dir / "synthetic_tca_executions.csv",
        "tca_quotes": sample_dir / "synthetic_tca_market_quotes.csv",
    }
    orders.to_csv(paths["tca_orders"], index=False)
    execs.to_csv(paths["tca_executions"], index=False)
    quotes.to_csv(paths["tca_quotes"], index=False)

    candles = generate_demo_candles("BTC/USD", "demo_alpha", "1h", 720)
    c_path = sample_dir / "synthetic_btc_usd_1h.csv"
    candles.to_csv(c_path, index=False)
    paths["btc_candles"] = c_path
    return paths
