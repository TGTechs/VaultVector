"""Source abstraction so providers can be swapped or backed up."""
from __future__ import annotations

from abc import ABC, abstractmethod

import pandas as pd


class DataSource(ABC):
    name: str

    @abstractmethod
    def fetch(self, start: str, end: str | None = None) -> pd.DataFrame:
        """Return a UTC-indexed DataFrame."""


def standardize(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """UTC DatetimeIndex, sorted, deduplicated, with source metadata."""
    out = df.copy()
    out.index = pd.to_datetime(out.index)
    if out.index.tz is None:
        out.index = out.index.tz_localize("UTC")
    else:
        out.index = out.index.tz_convert("UTC")
    out = out[~out.index.duplicated(keep="last")].sort_index()
    out.attrs["source"] = source
    return out
