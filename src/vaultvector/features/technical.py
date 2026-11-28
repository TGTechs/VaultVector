"""Technical features from a close/high/low price frame (prefix mkt_)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def rsi(close: pd.Series, window: int = 14) -> pd.Series:
    delta = close.diff()
    up = delta.clip(lower=0).rolling(window).mean()
    down = (-delta.clip(upper=0)).rolling(window).mean()
    rs = up / down.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def technical_features(df: pd.DataFrame, metal: str) -> pd.DataFrame:
    close = df[f"{metal}_close"]
    out = pd.DataFrame(index=df.index)
    # Include raw close price for target generation
    out[f"{metal}_close"] = close
    ret = np.log(close).diff()
    out[f"mkt_{metal}_ret_1d"] = ret
    for w in (5, 21, 63):
        out[f"mkt_{metal}_ret_{w}d"] = np.log(close).diff(w)
        out[f"mkt_{metal}_vol_{w}d"] = ret.rolling(w).std() * np.sqrt(252)
    for w in (20, 50, 200):
        out[f"mkt_{metal}_sma_gap_{w}"] = close / close.rolling(w).mean() - 1
    out[f"mkt_{metal}_rsi_14"] = rsi(close)
    out[f"mkt_{metal}_drawdown"] = close / close.cummax() - 1
    if f"{metal}_high" in df and f"{metal}_low" in df:
        tr = (df[f"{metal}_high"] - df[f"{metal}_low"]) / close
        out[f"mkt_{metal}_atr_14"] = tr.rolling(14).mean()
    return out


def gold_silver_ratio(df: pd.DataFrame) -> pd.Series:
    return (df["gold_close"] / df["silver_close"]).rename("mkt_gsr")
