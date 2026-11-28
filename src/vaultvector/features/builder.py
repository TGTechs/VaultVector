"""Assemble the model table. Feature groups are identified by prefix:
mkt_ (market), mac_ (macro), pln_ (planetary).
Planetary features are known in advance; market/macro features are lagged by one
day so a forecast made on day t only uses information available at day t.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

GROUPS = {"market": "mkt_", "macro": "mac_", "planetary": "pln_"}


def add_targets(df: pd.DataFrame, close_col: str, horizons: list[int],
                sideways_threshold: float) -> pd.DataFrame:
    out = df.copy()
    for h in horizons:
        fwd = np.log(df[close_col]).shift(-h) - np.log(df[close_col])
        out[f"target_ret_{h}d"] = fwd
        thr = sideways_threshold * np.sqrt(h)
        label = np.where(fwd > thr, 1, np.where(fwd < -thr, -1, 0)).astype(float)
        label[fwd.isna().to_numpy()] = np.nan
        out[f"target_dir_{h}d"] = label
    return out


def build_table(prices_features: pd.DataFrame, macro: pd.DataFrame | None,
                planetary: pd.DataFrame | None, lag_days: int = 1) -> pd.DataFrame:
    parts = [prices_features.shift(lag_days)]
    if macro is not None:
        m = macro.add_prefix("mac_").reindex(prices_features.index).ffill()
        parts.append(m.shift(lag_days))
    if planetary is not None:
        parts.append(planetary.reindex(prices_features.index))
    return pd.concat(parts, axis=1)


def select_groups(df: pd.DataFrame, groups: list[str]) -> pd.DataFrame:
    prefixes = tuple(GROUPS[g] for g in groups)
    cols = [c for c in df.columns if c.startswith(prefixes)]
    return df[cols]
