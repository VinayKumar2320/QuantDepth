"""Mocked HTTP tests for all 4 public exchange adapters + MarketDataService caching."""

from __future__ import annotations

import httpx
import pytest
from src.exchanges import (
    BinanceUSAdapter,
    BitstampAdapter,
    CoinbaseAdapter,
    ExchangeAPIError,
    KrakenAdapter,
    UnsupportedSymbolError,
)
from src.ingestion import MarketDataService


def _mock_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_coinbase_adapter_mocked():
    def handler(req: httpx.Request) -> httpx.Response:
        if "product_book" in req.url.path:
            return httpx.Response(
                200,
                json={
                    "pricebook": {
                        "time": "2026-12-22T12:00:00Z",
                        "bids": [{"price": "45000.00", "size": "1.5"}],
                        "asks": [{"price": "45001.00", "size": "2.0"}],
                    }
                },
            )
        if "ticker" in req.url.path:
            return httpx.Response(
                200,
                json={
                    "trades": [
                        {"trade_id": "1", "price": "45000.5", "size": "0.1", "side": "BUY", "time": "2026-12-22T12:00:00Z"}
                    ]
                },
            )
        return httpx.Response(
            200,
            json={"candles": [{"start": "1766400000", "open": "44900", "high": "45100", "low": "44800", "close": "45000", "volume": "120"}]},
        )

    adapter = CoinbaseAdapter(max_retries=0)
    async with _mock_client(handler) as client:
        ob = await adapter.fetch_order_book("BTC/USD", client=client)
        assert float(ob.best_bid) == 45000.0
        q = await adapter.fetch_quote("BTC/USD", client=client)
        assert float(q.mid_price) == 45000.5
        trades = await adapter.fetch_trades("BTC/USD", client=client)
        assert len(trades) == 1
        df = await adapter.fetch_candles("BTC/USD", client=client)
        assert len(df) == 1
        assert adapter.get_health().status == "connected"
        with pytest.raises(UnsupportedSymbolError):
            await adapter.fetch_quote("FAKE/EUR", client=client)


@pytest.mark.asyncio
async def test_kraken_adapter_mocked():
    def handler(req: httpx.Request) -> httpx.Response:
        if "Ticker" in req.url.path:
            return httpx.Response(
                200,
                json={"error": [], "result": {"XXBTZUSD": {"b": ["45000", "1", "1"], "a": ["45002", "1", "1"], "c": ["45001", "0.1"], "v": ["10", "100"], "o": "44500"}}},
            )
        if "Depth" in req.url.path:
            return httpx.Response(200, json={"error": [], "result": {"XXBTZUSD": {"bids": [["45000", "1.0", 1]], "asks": [["45002", "2.0", 1]]}}})
        if "Trades" in req.url.path:
            return httpx.Response(200, json={"error": [], "result": {"XXBTZUSD": [["45001", "0.5", 1766400000.0, "b", "m", ""]]}})
        return httpx.Response(200, json={"error": [], "result": {"XXBTZUSD": [[1766400000, "44900", "45100", "44800", "45000", "44950", "80", 10]]}})

    adapter = KrakenAdapter(max_retries=0)
    async with _mock_client(handler) as client:
        assert float((await adapter.fetch_quote("BTC/USD", client=client)).best_bid) == 45000.0
        assert len((await adapter.fetch_order_book("BTC/USD", client=client)).asks) == 1
        assert len(await adapter.fetch_trades("BTC/USD", client=client)) == 1
        assert len(await adapter.fetch_candles("BTC/USD", client=client)) == 1


@pytest.mark.asyncio
async def test_bitstamp_and_binance_us_mocked():
    def bs_handler(req: httpx.Request) -> httpx.Response:
        if "ticker" in req.url.path:
            return httpx.Response(200, json={"bid": "45000", "ask": "45001", "last": "45000.5", "volume": "50", "timestamp": "1766400000"})
        if "order_book" in req.url.path:
            return httpx.Response(200, json={"timestamp": "1766400000", "bids": [["45000", "1.0"]], "asks": [["45001", "1.0"]]})
        if "transactions" in req.url.path:
            return httpx.Response(200, json=[{"date": "1766400000", "tid": "99", "price": "45000", "amount": "0.2", "type": "0"}])
        return httpx.Response(200, json={"data": {"ohlc": [{"timestamp": "1766400000", "open": "44900", "high": "45100", "low": "44800", "close": "45000", "volume": "30"}]}})

    bs = BitstampAdapter(max_retries=0)
    async with _mock_client(bs_handler) as client:
        assert float((await bs.fetch_quote("BTC/USD", client=client)).mid_price) == 45000.5
        assert len((await bs.fetch_order_book("BTC/USD", client=client)).bids) == 1
        assert len(await bs.fetch_trades("BTC/USD", client=client)) == 1
        assert len(await bs.fetch_candles("BTC/USD", client=client)) == 1

    def bn_handler(req: httpx.Request) -> httpx.Response:
        if "ticker/24hr" in req.url.path:
            return httpx.Response(200, json={"bidPrice": "45000", "askPrice": "45002", "lastPrice": "45001", "volume": "120", "closeTime": 1766400000000})
        if "depth" in req.url.path:
            return httpx.Response(200, json={"lastUpdateId": 77, "bids": [["45000", "1.0"]], "asks": [["45002", "1.0"]]})
        if "trades" in req.url.path:
            return httpx.Response(200, json=[{"id": 1, "price": "45001", "qty": "0.1", "time": 1766400000000, "isBuyerMaker": False}])
        return httpx.Response(200, json=[[1766400000000, "44900", "45100", "44800", "45000", "60"]])

    bn = BinanceUSAdapter(max_retries=0)
    async with _mock_client(bn_handler) as client:
        assert float((await bn.fetch_quote("BTC/USD", client=client)).mid_price) == 45001.0
        assert (await bn.fetch_order_book("BTC/USD", client=client)).sequence_number == 77
        assert len(await bn.fetch_trades("BTC/USD", client=client)) == 1
        assert len(await bn.fetch_candles("BTC/USD", client=client)) == 1


@pytest.mark.asyncio
async def test_rate_limit_and_error_handling():
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "0.01"})

    adapter = CoinbaseAdapter(max_retries=1)
    async with _mock_client(handler) as client:
        with pytest.raises(ExchangeAPIError):
            await adapter.fetch_order_book("BTC/USD", client=client)
        assert adapter.get_health().status == "unavailable"


def test_market_data_service_cache_and_health():
    svc = MarketDataService()
    svc._cache_set("k1", {"ok": True}, ttl=60)
    assert svc._cache_get("k1") == {"ok": True}
    assert svc._cache_get("missing") is None
    stats = svc.get_cache_stats()
    assert stats["hits"] == 1 and stats["misses"] == 1
    svc.clear_cache()
    assert svc.get_cache_stats()["entries"] == 0
    assert len(svc.get_exchange_health("offline")) == 3
    assert len(svc.available_exchanges("live")) == 4
