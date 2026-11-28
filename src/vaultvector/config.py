"""Central configuration loader (configs/config.yaml + environment)."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

try:
    from dotenv import load_dotenv
    load_dotenv()  # loads .env from project root
except ImportError:
    pass

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "configs"


@lru_cache(maxsize=1)
def load_config(path: str | None = None) -> dict[str, Any]:
    cfg_path = Path(path) if path else CONFIG_DIR / "config.yaml"
    with open(cfg_path, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)

    # Load NSE symbols from separate YAML (flattened)
    cfg["nse_symbols"] = load_nse_symbols()

    return cfg


def load_nse_symbols() -> dict[str, Any]:
    """Load NSE symbols configuration as a flat dict."""
    nse_symbols_path = CONFIG_DIR / "nse_symbols.yaml"
    if nse_symbols_path.exists():
        with open(nse_symbols_path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
            # Flatten nested dicts
            flat = {}
            for key, value in data.items():
                if isinstance(value, dict):
                    flat.update(value)
                else:
                    flat[key] = value
            return flat
    return {}


def data_dir(*parts: str) -> Path:
    base = ROOT / load_config()["project"]["data_dir"]
    p = base.joinpath(*parts)
    p.mkdir(parents=True, exist_ok=True)
    return p


def env(name: str, default: str | None = None) -> str | None:
    return os.environ.get(name, default)
