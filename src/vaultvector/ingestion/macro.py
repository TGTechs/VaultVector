"""Macro series from FRED. Needs FRED_API_KEY in the environment."""
from __future__ import annotations

import pandas as pd

from vaultvector.config import env, load_config
from vaultvector.ingestion.base import DataSource, standardize


class FredSource(DataSource):
    name = "fred"

    def __init__(self, series: dict[str, str], api_key: str | None = None):
        self.series = series
        self.api_key = api_key or env("FRED_API_KEY")

    def fetch(self, start: str, end: str | None = None) -> pd.DataFrame:
        if not self.api_key:
            raise RuntimeError("FRED_API_KEY is not set (see .env.example)")
        from fredapi import Fred

        fred = Fred(api_key=self.api_key)
        cols = {k: fred.get_series(code, observation_start=start, observation_end=end)
                for k, code in self.series.items()}
        return standardize(pd.DataFrame(cols), self.name)


def fetch_macro(start: str | None = None) -> pd.DataFrame:
    cfg = load_config()
    return FredSource(cfg["fred_series"]).fetch(start or cfg["history_start"])
