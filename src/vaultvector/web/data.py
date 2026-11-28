"""Data access helpers for the VaultVector web UI."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from datetime import datetime, UTC
from vaultvector.config import data_dir, load_config


def _load_parquet(name: str) -> pd.DataFrame | None:
    """Load a parquet file by name (relative to raw/ or processed/)."""
    try:
        if name.startswith("raw/"):
            path = data_dir("raw") / name
        elif name.startswith("processed/"):
            path = data_dir("processed") / name
        else:
            path = data_dir("raw") / name

        if not path.exists():
            return None
        return pd.read_parquet(path)
    except Exception as e:
        return None


def metals() -> pd.DataFrame | None:
    """Load metals price data."""
    return _load_parquet("metals.parquet")


def market_context() -> pd.DataFrame | None:
    """Load market context data."""
    return _load_parquet("market_context.parquet")


def macro() -> pd.DataFrame | None:
    """Load macro data."""
    return _load_parquet("macro.parquet")


def planetary() -> pd.DataFrame | None:
    """Load planetary features data."""
    return _load_parquet("processed/planetary.parquet")


def live_planetary_positions(sidereal: bool = True, ayanamsa: str = "lahiri") -> list[dict[str, Any]] | None:
    """Get current planetary positions from Swiss Ephemeris."""
    try:
        from vaultvector.planetary.ephemeris import positions
        p = load_config()["planetary"]
        pos = positions(datetime.now(UTC), p["sidereal"], p["ayanamsa"])
        rows = [{"body": k, "longitude": round(v["lon"], 2), "sign": int(v["lon"] // 30),
                 "retrograde": v["retro"]} for k, v in pos.items()]
        return rows
    except ImportError:
        return None