"""Parquet storage helper for historical OHLCV datasets."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.config import settings
from src.utils import resolve_safe_path


class ParquetStore:
    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = Path(base_dir) if base_dir else settings.parquet_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _file_path(self, exchange: str, symbol: str, interval: str, tag: str = "") -> Path:
        sym_clean = symbol.replace("/", "_")
        suffix = f"_{tag}" if tag else ""
        return resolve_safe_path(self.base_dir, f"{exchange}_{sym_clean}_{interval}{suffix}.parquet")

    def write(self, df: pd.DataFrame, exchange: str, symbol: str, interval: str, tag: str = "") -> Path:
        path = self._file_path(exchange, symbol, interval, tag)
        df.to_parquet(path, index=False, engine="pyarrow")
        return path

    def read(self, exchange: str, symbol: str, interval: str, tag: str = "") -> pd.DataFrame | None:
        path = self._file_path(exchange, symbol, interval, tag)
        if not path.exists():
            return None
        return pd.read_parquet(path, engine="pyarrow")
