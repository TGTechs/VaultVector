"""Walk-forward validation with an embargo gap. Shuffling time series is never allowed."""
from __future__ import annotations

from collections.abc import Iterator

import numpy as np
import pandas as pd


def walk_forward_splits(n: int, n_splits: int, min_train: int,
                        gap: int = 0) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Expanding-window splits. Test blocks are contiguous and strictly after train+gap."""
    test_size = (n - min_train - gap) // n_splits
    if test_size <= 0:
        raise ValueError("Not enough data for the requested splits")
    for i in range(n_splits):
        train_end = min_train + i * test_size
        test_start = train_end + gap
        test_end = test_start + test_size
        yield np.arange(0, train_end), np.arange(test_start, min(test_end, n))


def directional_accuracy(y_true: pd.Series, y_pred: pd.Series) -> float:
    mask = y_true.notna() & y_pred.notna()
    return float((y_true[mask] == y_pred[mask]).mean())
