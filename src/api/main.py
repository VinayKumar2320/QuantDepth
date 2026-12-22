"""FastAPI REST backend exposing all CryptoQuant analytical engines."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from src import __version__
from src.analytics import compute_cross_exchange_deviations
from src.anomalies import detect_anomalies, events_to_df
from src.backtesting import STRATEGY_CATALOG, run_backtest
from src.config import SUPPORTED_ASSETS, SUPPORTED_SYMBOLS, settings
from src.execution import compare_exchange_execution, simulate_order_execution
from src.ingestion import (
    DEMO_EXCHANGES,
    MarketDataService,
    generate_demo_anomaly_scenarios,
    generate_demo_portfolio,
    generate_demo_tca_datasets,
)
from src.liquidity import analyze_order_book, compare_liquidity
from src.models import OrderSide, OrderType
from src.portfolio import PortfolioLedger
from src.regimes import analyze_strategy_by_regime, classify_market_regimes
from src.reporting import generate_excel_report, generate_pdf_report
from src.risk import calculate_risk_metrics, run_stress_tests
from src.routing import simulate_smart_order_routing
from src.storage import DatabaseManager
from src.tca import analyze_tca
from src.utils import resolve_safe_path

START_TIME = time.monotonic()

app = FastAPI(
    title="CryptoQuant API",
    version=__version__,
    description="Read-only Multi-Exchange Cryptocurrency Liquidity, Trade Execution & Quantitative Risk Intelligence API.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

market_service = MarketDataService()
db = DatabaseManager()
db.seed_reference_data()


class ExecutionRequest(BaseModel):
    symbol: str = "BTC/USD"
    exchange: str = "demo_alpha"
    side: Literal["buy", "sell"] = "buy"
    order_type: Literal["market", "limit"] = "market"
    requested_quantity: float | None = Field(default=5.0, gt=0)
    requested_notional: float | None = Field(default=None, gt=0)
    limit_price: float | None = Field(default=None, gt=0)
    fee_rate: float = Field(default=0.0010, ge=0.0, le=0.05)
    mode: Literal["offline", "live"] = "offline"


class CompareExecutionRequest(BaseModel):
    symbol: str = "BTC/USD"
    side: Literal["buy", "sell"] = "buy"
    requested_quantity: float = Field(default=5.0, gt=0)
    mode: Literal["offline", "live"] = "offline"
    exchanges: list[str] | None = None


class RouteRequest(CompareExecutionRequest):
    min_order_size: float = Field(default=0.0, ge=0.0)


class BacktestRequest(BaseModel):
    symbol: str = "BTC/USD"
    exchange: str = "demo_alpha"
    strategy: str = "ma_crossover"
    interval: str = "1h"
    initial_capital: float = Field(default=100_000.0, gt=0)
    fee_rate: float = Field(default=0.0010, ge=0.0, le=0.05)
    slippage_bps: float = Field(default=5.0, ge=0.0, le=500.0)
    parameters: dict[str, Any] = Field(default_factory=dict)
    mode: Literal["offline", "live"] = "offline"


class BacktestCompareRequest(BaseModel):
    symbol: str = "BTC/USD"
    exchange: str = "demo_alpha"
    interval: str = "1h"
    initial_capital: float = Field(default=100_000.0, gt=0)
    fee_rate: float = Field(default=0.0010, ge=0.0, le=0.05)
    slippage_bps: float = Field(default=5.0, ge=0.0, le=500.0)
    strategies: list[str] = Field(default_factory=lambda: ["ma_crossover", "mean_reversion", "momentum", "buy_and_hold"])
    mode: Literal["offline", "live"] = "offline"


class RiskRequest(BaseModel):
    symbol: str = "BTC/USD"
    exchange: str = "demo_alpha"
    interval: str = "1h"
    confidence_level: float = Field(default=0.95, gt=0.5, lt=1.0)
    risk_free_rate: float = Field(default=0.04, ge=0.0, le=0.25)
    mode: Literal["offline", "live"] = "offline"


class AnomalyDetectRequest(BaseModel):
    scenario: str = "isolated_exchange_spike"
    z_threshold: float = Field(default=3.5, gt=1.0, le=10.0)


class ReportGenerateRequest(BaseModel):
    format: Literal["excel", "pdf", "json"] = "excel"
    symbol: str = "BTC/USD"
    mode: Literal["offline", "live"] = "offline"


@app.get("/api/v1/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": __version__,
        "uptime_seconds": round(time.monotonic() - START_TIME, 2),
        "timestamp": datetime.now(UTC).isoformat(),
        "database_size_bytes": db.get_db_size_bytes(),
        "table_counts": db.get_table_counts(),
        "cache": market_service.get_cache_stats(),
    }


@app.get("/api/v1/exchanges")
async def list_exchanges(mode: Literal["offline", "live"] = "offline") -> dict[str, Any]:
    items = [h.model_dump(mode="json") for h in market_service.get_exchange_health(mode=mode)]
    return {"mode": mode, "exchanges": items}


@app.get("/api/v1/markets")
async def list_markets() -> dict[str, Any]:
    return {"assets": SUPPORTED_ASSETS, "symbols": SUPPORTED_SYMBOLS, "strategies": list(STRATEGY_CATALOG.keys())}


@app.get("/api/v1/market/overview")
async def market_overview(symbol: str = "BTC/USD", mode: Literal["offline", "live"] = "offline") -> dict[str, Any]:
    quotes, errors = await market_service.fetch_quotes_async(symbol, mode=mode)
    df = compute_cross_exchange_deviations(quotes)
    return {
        "symbol": symbol,
        "mode": mode,
        "overview": df.to_dict(orient="records"),
        "errors": errors,
    }


@app.get("/api/v1/market/orderbook")
async def market_orderbook(
    symbol: str = "BTC/USD",
    exchange: str = "demo_alpha",
    limit: int = 30,
    mode: Literal["offline", "live"] = "offline",
) -> dict[str, Any]:
    books, errors = await market_service.fetch_order_books_async(symbol, [exchange], limit=limit, mode=mode)
    if exchange not in books:
        raise HTTPException(status_code=502, detail=errors.get(exchange, "Order book unavailable"))
    ob = books[exchange]
    return {
        "exchange": ob.exchange,
        "symbol": ob.symbol,
        "data_source": ob.data_source.value,
        "quality_status": ob.data_quality_status.value,
        "snapshot_timestamp": ob.snapshot_timestamp.isoformat(),
        "bids": [{"price": float(lvl.price), "quantity": float(lvl.quantity), "notional": float(lvl.notional_value)} for lvl in ob.bids],
        "asks": [{"price": float(lvl.price), "quantity": float(lvl.quantity), "notional": float(lvl.notional_value)} for lvl in ob.asks],
    }


@app.get("/api/v1/market/history")
async def market_history(
    symbol: str = "BTC/USD",
    exchange: str = "demo_alpha",
    interval: str = "1h",
    limit: int = 200,
    mode: Literal["offline", "live"] = "offline",
) -> dict[str, Any]:
    df, source, err = await market_service.fetch_candles_async(symbol, exchange, interval=interval, limit=limit, mode=mode)
    if err or df.empty:
        raise HTTPException(status_code=502, detail=err or "Historical candles unavailable")
    df_out = df.copy()
    df_out["timestamp"] = df_out["timestamp"].astype(str)
    return {"exchange": exchange, "symbol": symbol, "interval": interval, "data_source": source.value, "candles": df_out.to_dict(orient="records")}


@app.get("/api/v1/liquidity/metrics")
async def liquidity_metrics(
    symbol: str = "BTC/USD",
    exchange: str = "demo_alpha",
    mode: Literal["offline", "live"] = "offline",
) -> dict[str, Any]:
    books, errors = await market_service.fetch_order_books_async(symbol, [exchange], limit=50, mode=mode)
    if exchange not in books:
        raise HTTPException(status_code=502, detail=errors.get(exchange, "Order book unavailable"))
    return analyze_order_book(books[exchange])


@app.get("/api/v1/liquidity/compare")
async def liquidity_compare(symbol: str = "BTC/USD", mode: Literal["offline", "live"] = "offline") -> dict[str, Any]:
    books, errors = await market_service.fetch_order_books_async(symbol, limit=50, mode=mode)
    df = compare_liquidity(books)
    return {"symbol": symbol, "mode": mode, "comparison": df.to_dict(orient="records"), "errors": errors}


@app.post("/api/v1/execution/simulate")
async def execution_simulate(req: ExecutionRequest) -> dict[str, Any]:
    books, errors = await market_service.fetch_order_books_async(req.symbol, [req.exchange], limit=100, mode=req.mode)
    if req.exchange not in books:
        raise HTTPException(status_code=502, detail=errors.get(req.exchange, "Order book unavailable"))
    try:
        res = simulate_order_execution(
            order_book=books[req.exchange],
            side=OrderSide(req.side),
            requested_quantity=req.requested_quantity,
            requested_notional=req.requested_notional,
            order_type=OrderType(req.order_type),
            limit_price=req.limit_price,
            fee_rate=Decimal(str(req.fee_rate)),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return res.model_dump(mode="json")


@app.post("/api/v1/execution/compare")
async def execution_compare(req: CompareExecutionRequest) -> dict[str, Any]:
    books, errors = await market_service.fetch_order_books_async(req.symbol, req.exchanges, limit=100, mode=req.mode)
    df = compare_exchange_execution(books, side=req.side, requested_quantity=req.requested_quantity)
    return {"symbol": req.symbol, "side": req.side, "comparison": df.to_dict(orient="records"), "errors": errors}


@app.post("/api/v1/execution/route")
async def execution_route(req: RouteRequest) -> dict[str, Any]:
    books, errors = await market_service.fetch_order_books_async(req.symbol, req.exchanges, limit=100, mode=req.mode)
    out = simulate_smart_order_routing(
        order_books=books,
        side=req.side,
        requested_quantity=req.requested_quantity,
        min_order_size=req.min_order_size,
    )
    out["errors"] = errors
    return out


@app.post("/api/v1/tca/analyze")
async def tca_analyze() -> dict[str, Any]:
    orders, execs, quotes = generate_demo_tca_datasets()
    res = analyze_tca(orders, execs, quotes)
    return {
        "data_source": "synthetic",
        "summary": res["summary"],
        "by_exchange": res["by_exchange"].to_dict(orient="records"),
        "by_asset": res["by_asset"].to_dict(orient="records"),
        "diagnostics": res["diagnostics"][:20],
    }


@app.post("/api/v1/portfolio/analyze")
async def portfolio_analyze() -> dict[str, Any]:
    ledger = PortfolioLedger(generate_demo_portfolio())
    summary = ledger.summarize()
    return {
        "is_simulated": True,
        "gross_exposure_usd": summary["gross_exposure_usd"],
        "net_exposure_usd": summary["net_exposure_usd"],
        "unrealized_pnl_usd": summary["unrealized_pnl_usd"],
        "fees_paid_usd": summary["fees_paid_usd"],
        "total_pnl_usd": summary["total_pnl_usd"],
        "concentration_hhi": summary["concentration_hhi"],
        "positions": summary["positions_df"].to_dict(orient="records"),
    }


@app.post("/api/v1/risk/calculate")
async def risk_calculate(req: RiskRequest) -> dict[str, Any]:
    df, source, err = await market_service.fetch_candles_async(req.symbol, req.exchange, req.interval, 360, req.mode)
    if err or df.empty:
        raise HTTPException(status_code=502, detail=err or "Historical data unavailable")
    rets = df["close"].pct_change().dropna()
    m = calculate_risk_metrics(rets, interval=req.interval, confidence_level=req.confidence_level, risk_free_rate_annual=req.risk_free_rate)
    m.pop("drawdown_series", None)
    m["data_source"] = source.value
    return m


@app.post("/api/v1/risk/stress-test")
async def risk_stress_test() -> dict[str, Any]:
    ledger = PortfolioLedger(generate_demo_portfolio())
    summary = ledger.summarize()
    stress_df = run_stress_tests(summary["positions_df"])
    return {"is_simulated": True, "scenarios": stress_df.to_dict(orient="records")}


@app.post("/api/v1/backtest/run")
async def backtest_run(req: BacktestRequest) -> dict[str, Any]:
    if req.strategy not in STRATEGY_CATALOG:
        raise HTTPException(status_code=400, detail=f"Unknown strategy '{req.strategy}'")
    df, source, err = await market_service.fetch_candles_async(req.symbol, req.exchange, req.interval, 500, req.mode)
    if err or df.empty:
        raise HTTPException(status_code=502, detail=err or "Candles unavailable")
    res = run_backtest(
        df,
        strategy=req.strategy,
        parameters=req.parameters,
        interval=req.interval,
        initial_capital=req.initial_capital,
        fee_rate=req.fee_rate,
        slippage_bps=req.slippage_bps,
    )
    return {"data_source": source.value, "metrics": res["metrics"]}


@app.post("/api/v1/backtest/compare")
async def backtest_compare(req: BacktestCompareRequest) -> dict[str, Any]:
    df, source, err = await market_service.fetch_candles_async(req.symbol, req.exchange, req.interval, 500, req.mode)
    if err or df.empty:
        raise HTTPException(status_code=502, detail=err or "Candles unavailable")
    results = []
    for strat in req.strategies:
        if strat in STRATEGY_CATALOG:
            res = run_backtest(
                df, strategy=strat, interval=req.interval, initial_capital=req.initial_capital,
                fee_rate=req.fee_rate, slippage_bps=req.slippage_bps,
            )
            results.append(res["metrics"])
    return {"data_source": source.value, "results": results}


@app.post("/api/v1/regimes/analyze")
async def regimes_analyze(req: BacktestRequest) -> dict[str, Any]:
    df, source, err = await market_service.fetch_candles_async(req.symbol, req.exchange, req.interval, 500, req.mode)
    if err or df.empty:
        raise HTTPException(status_code=502, detail=err or "Candles unavailable")
    reg_df = classify_market_regimes(df, interval=req.interval)
    bt = run_backtest(df, strategy=req.strategy, interval=req.interval, fee_rate=req.fee_rate, slippage_bps=req.slippage_bps)
    by_vol = analyze_strategy_by_regime(bt["equity_df"], reg_df, "vol_regime", req.interval)
    by_trend = analyze_strategy_by_regime(bt["equity_df"], reg_df, "trend_regime", req.interval)
    return {
        "data_source": source.value,
        "by_volatility_regime": by_vol.to_dict(orient="records"),
        "by_trend_regime": by_trend.to_dict(orient="records"),
    }


@app.get("/api/v1/anomalies")
async def get_anomalies() -> dict[str, Any]:
    scenarios = generate_demo_anomaly_scenarios()
    all_events = []
    for name, df in scenarios.items():
        ev = detect_anomalies(df)
        for e in ev:
            d = e.model_dump(mode="json")
            d["scenario"] = name
            all_events.append(d)
    return {"data_source": "synthetic", "count": len(all_events), "events": all_events}


@app.post("/api/v1/anomalies/detect")
async def post_anomalies_detect(req: AnomalyDetectRequest) -> dict[str, Any]:
    scenarios = generate_demo_anomaly_scenarios()
    if req.scenario not in scenarios:
        raise HTTPException(status_code=400, detail=f"Unknown scenario '{req.scenario}'. Valid: {list(scenarios.keys())}")
    events = detect_anomalies(scenarios[req.scenario], z_threshold=req.z_threshold)
    return {"scenario": req.scenario, "count": len(events), "events": [e.model_dump(mode="json") for e in events]}


@app.post("/api/v1/reports/generate")
async def reports_generate(req: ReportGenerateRequest) -> dict[str, Any]:
    quotes, _ = await market_service.fetch_quotes_async(req.symbol, mode=req.mode)
    books, _ = await market_service.fetch_order_books_async(req.symbol, limit=30, mode=req.mode)
    ov_df = compute_cross_exchange_deviations(quotes)
    liq_df = compare_liquidity(books)
    ex_comp = compare_exchange_execution(books, "buy", 5.0)
    ledger = PortfolioLedger(generate_demo_portfolio())
    p_sum = ledger.summarize()
    candles, _, _ = await market_service.fetch_candles_async(req.symbol, "demo_alpha" if req.mode == "offline" else "coinbase", "1h", 360, req.mode)
    risk = calculate_risk_metrics(candles["close"].pct_change().dropna(), interval="1h") if not candles.empty else {}
    stress = run_stress_tests(p_sum["positions_df"])
    bt_rows = [
        run_backtest(candles, s, interval="1h")["metrics"]
        for s in ("ma_crossover", "mean_reversion", "momentum", "buy_and_hold")
    ] if not candles.empty else []
    bt_df = pd.DataFrame(bt_rows)
    o_tca, e_tca, q_tca = generate_demo_tca_datasets()
    tca_res = analyze_tca(o_tca, e_tca, q_tca)
    anoms = events_to_df(detect_anomalies(generate_demo_anomaly_scenarios()["isolated_exchange_spike"]))

    ts = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    if req.format == "excel":
        out = resolve_safe_path(settings.export_dir, f"cryptoquant_report_{ts}.xlsx")
        first_ex = next(iter(books.keys()), "demo_alpha")
        ob_levels = (
            pd.DataFrame([{"side": "bid", "price": float(lvl.price), "quantity": float(lvl.quantity), "notional": float(lvl.notional_value)} for lvl in books[first_ex].bids[:20]])
            if first_ex in books else pd.DataFrame()
        )
        generate_excel_report(
            out, req.mode, ov_df, ex_comp, ob_levels, liq_df, pd.DataFrame(), pd.DataFrame(),
            tca_res["orders"], p_sum["positions_df"], risk, stress, bt_df, anoms,
        )
        return {"format": "excel", "path": str(out), "generated_at": ts}
    elif req.format == "pdf":
        out = resolve_safe_path(settings.export_dir, f"cryptoquant_report_{ts}.pdf")
        generate_pdf_report(out, "CryptoQuant Quantitative Research Report", req.mode, liq_df, ex_comp, p_sum, risk, bt_df, tca_res["summary"], anoms)
        return {"format": "pdf", "path": str(out), "generated_at": ts}
    return {
        "format": "json",
        "generated_at": ts,
        "mode": req.mode,
        "liquidity": liq_df.to_dict(orient="records"),
        "execution_comparison": ex_comp.to_dict(orient="records"),
        "portfolio_total_pnl": p_sum["total_pnl_usd"],
        "tca_summary": tca_res["summary"],
        "backtest_summary": bt_df.to_dict(orient="records"),
    }


__all__ = ["app", "DEMO_EXCHANGES"]
