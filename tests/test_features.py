import numpy as np
import pandas as pd

from vaultvector.features.builder import add_targets, select_groups
from vaultvector.features.technical import technical_features


def _prices(n=300):
    idx = pd.date_range("2022-01-01", periods=n, tz="UTC")
    close = pd.Series(1800 + np.cumsum(np.random.default_rng(0).normal(0, 5, n)), index=idx)
    return pd.DataFrame({"gold_close": close, "gold_high": close + 3, "gold_low": close - 3})


def test_targets_use_future_only():
    df = add_targets(_prices(), "gold_close", [5], 0.003)
    assert df["target_ret_5d"].iloc[-5:].isna().all()


def test_group_selection():
    f = technical_features(_prices(), "gold")
    assert len(select_groups(f, ["market"]).columns) == len(f.columns)
    assert select_groups(f, ["planetary"]).shape[1] == 0
