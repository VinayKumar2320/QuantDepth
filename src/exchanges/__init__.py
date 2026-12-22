from .base import BaseExchangeAdapter, ExchangeAPIError, UnsupportedSymbolError
from .binance_us import BinanceUSAdapter
from .bitstamp import BitstampAdapter
from .coinbase import CoinbaseAdapter
from .kraken import KrakenAdapter


def build_default_adapters() -> dict[str, BaseExchangeAdapter]:
    return {
        "coinbase": CoinbaseAdapter(),
        "kraken": KrakenAdapter(),
        "bitstamp": BitstampAdapter(),
        "binance_us": BinanceUSAdapter(),
    }


__all__ = [
    "BaseExchangeAdapter",
    "BinanceUSAdapter",
    "BitstampAdapter",
    "CoinbaseAdapter",
    "ExchangeAPIError",
    "KrakenAdapter",
    "UnsupportedSymbolError",
    "build_default_adapters",
]
