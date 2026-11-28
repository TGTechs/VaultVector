"""Baselines and the ablation runner (market / +macro / +planetary / planetary only)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from vaultvector.features.builder import select_groups
from vaultvector.models.validation import directional_accuracy, walk_forward_splits

ABLATIONS = {
    "market_only": ["market"],
    "market_macro": ["market", "macro"],
    "market_macro_planetary": ["market", "macro", "planetary"],
    "planetary_only": ["planetary"],
}


def naive_majority(y_train: pd.Series) -> float:
    return float(y_train.mode().iloc[0])


def run_ablation(table: pd.DataFrame, target: str, n_splits: int, min_train: int,
                 gap: int) -> pd.DataFrame:
    """Walk-forward LightGBM per feature configuration. Returns accuracy per config and the
    majority-class baseline. Requires the 'ml' extra."""
    from lightgbm import LGBMClassifier

    data = table.dropna(subset=[target])
    y = data[target].astype(int)
    results = []
    for name, groups in ABLATIONS.items():
        X = select_groups(data, groups).fillna(0)
        if X.shape[1] == 0:
            continue
        accs, base = [], []
        for tr, te in walk_forward_splits(len(data), n_splits, min_train, gap):
            model = LGBMClassifier(n_estimators=200, learning_rate=0.03, max_depth=4,
                                   subsample=0.8, colsample_bytree=0.8, verbose=-1)
            model.fit(X.iloc[tr], y.iloc[tr])
            pred = pd.Series(model.predict(X.iloc[te]), index=y.index[te])
            accs.append(directional_accuracy(y.iloc[te], pred))
            maj = naive_majority(y.iloc[tr])
            base.append(directional_accuracy(y.iloc[te], pd.Series(maj, index=y.index[te])))
        results.append({"config": name, "acc_mean": np.mean(accs), "acc_std": np.std(accs),
                        "majority_baseline": np.mean(base)})
    return pd.DataFrame(results)
