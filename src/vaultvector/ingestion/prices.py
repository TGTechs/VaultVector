"""Market price ingestion (Yahoo Finance by default; swap via DataSource)."""
from __future__ import annotations

import pandas as pd

from vaultvector.config import data_dir, load_config
from vaultvector.ingestion.base import DataSource, standardize


class YahooSource(DataSource):
    name = "yahoo"

    def __init__(self, tickers: dict[str, str]):
        self.tickers = tickers

    def fetch(self, start: str, end: str | None = None) -> pd.DataFrame:
        import yfinance as yf  # lazy import keeps core install light

        frames = {}
        for key, ticker in self.tickers.items():
            raw = yf.download(ticker, start=start, end=end, auto_adjust=False, progress=False)
            if raw.empty:
                continue
            if isinstance(raw.columns, pd.MultiIndex):
                raw.columns = raw.columns.get_level_values(0)
            raw = raw.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
            raw.columns = [f"{key}_{c}" for c in raw.columns]
            frames[key] = raw
        df = pd.concat(frames.values(), axis=1) if frames else pd.DataFrame()
        return standardize(df, self.name)


def fetch_metals(start: str | None = None) -> pd.DataFrame:
    cfg = load_config()
    tickers = {k: v["spot"] for k, v in cfg["metals"].items()}
    return YahooSource(tickers).fetch(start or cfg["history_start"])


def fetch_market_context(start: str | None = None) -> pd.DataFrame:
    cfg = load_config()
    return YahooSource(cfg["market_tickers"]).fetch(start or cfg["history_start"])


def save_raw(df: pd.DataFrame, name: str) -> str:
    path = data_dir("raw") / f"{name}.parquet"
    df.to_parquet(path)
    return str(path)
