"""Date-wise prediction service using trained models and planetary features."""
from __future__ import annotations

import json
import pickle
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from vaultvector.config import data_dir, load_config
from vaultvector.features.builder import add_targets, build_table, select_groups
from vaultvector.features.technical import gold_silver_ratio, technical_features
from vaultvector.planetary.engine import daily_features, get_engine
from vaultvector.ingestion.macro import fetch_macro
from vaultvector.ingestion.prices import fetch_metals, fetch_market_context, save_raw

import pandas as pd


def _load_cached(name: str, subdir: str = "raw") -> pd.DataFrame | None:
    """Load cached parquet from data/raw/ or data/processed/."""
    try:
        path = data_dir(subdir) / f"{name}.parquet"
        if not path.exists():
            return None
        return pd.read_parquet(path)
    except Exception:
        return None


MODEL_DIR = data_dir("models")


def prepare_features_for_date(
    target_date: str,
    metal: str = "gold",
    horizons: list[int] | None = None,
    include_market: bool = True,
    include_macro: bool = True,
    include_planetary: bool = True,
) -> pd.DataFrame:
    """Prepare feature row for a specific date using cached data (no live API calls).

    Args:
        target_date: Date to predict for (YYYY-MM-DD)
        metal: Metal to predict ('gold' or 'silver')
        horizons: Forecast horizons in days
        include_market: Include market technical features
        include_macro: Include macro features
        include_planetary: Include planetary features

    Returns:
        Single-row DataFrame with features for the target date
    """
    cfg = load_config()
    horizons = horizons or cfg["forecast"]["horizons_days"]
    history_start = cfg["history_start"]

    # Load cached data up to target date (no look-ahead)
    target_ts = pd.Timestamp(target_date, tz="UTC")

    # Metals & market context from cached parquet
    metals_df = _load_cached("metals", "raw")
    market_df = _load_cached("market_context", "raw")

    if metals_df is not None:
        metals_df = metals_df[metals_df.index <= target_ts]
    if market_df is not None:
        market_df = market_df[market_df.index <= target_ts]

    if metals_df is None or metals_df.empty:
        # Fallback to live fetch if cache missing
        metals_df = fetch_metals(history_start)
        metals_df = metals_df[metals_df.index <= target_ts]
    if market_df is None or market_df.empty:
        market_df = fetch_market_context(history_start)
        market_df = market_df[market_df.index <= target_ts]

    # Build technical features for the metal
    prices_df = pd.concat([metals_df, market_df], axis=1, sort=True)
    tech_features = technical_features(prices_df, metal)

    # Add gold/silver ratio
    if "gold_close" in prices_df.columns and "silver_close" in prices_df.columns:
        tech_features["mkt_gsr"] = gold_silver_ratio(prices_df)

    parts = [tech_features]

    # Macro features (lagged by 1 day)
    if include_macro:
        try:
            macro_df = _load_cached("macro", "raw")
            if macro_df is None or macro_df.empty:
                macro_df = fetch_macro(history_start)
            macro_df = macro_df[macro_df.index <= target_ts]
            macro_lagged = macro_df.add_prefix("mac_").reindex(tech_features.index).ffill().shift(1)
            parts.append(macro_lagged)
        except RuntimeError:
            pass  # FRED_API_KEY not set

    # Planetary features (known in advance, NOT lagged) - LOAD FROM CACHED PARQUET
    if include_planetary:
        try:
            pln_df = _load_cached("planetary", "processed")
            if pln_df is not None and not pln_df.empty:
                pln_df = pln_df[pln_df.index <= target_ts]
                parts.append(pln_df)
            else:
                # Fallback: generate on the fly (slow)
                p_cfg = cfg["planetary"]
                end_date = (target_ts + pd.Timedelta(days=max(horizons))).strftime("%Y-%m-%d")
                pln_df = daily_features(
                    history_start, end_date,
                    sidereal=p_cfg["sidereal"],
                    ayanamsa=p_cfg["ayanamsa"]
                )
                pln_df = pln_df[pln_df.index <= target_ts]
                parts.append(pln_df)
        except Exception:
            pass  # Skip planetary if any error

    # Combine all features
    combined = pd.concat(parts, axis=1, sort=True)

    # Get the row for target_date (or last available if exact date not in index)
    if target_ts in combined.index:
        feature_row = combined.loc[[target_ts]]
    else:
        # Use last available row (most recent data)
        available = combined[combined.index <= target_ts]
        if len(available) == 0:
            raise ValueError(f"No data available for {target_date}")
        feature_row = available.iloc[[-1]]

    return feature_row.fillna(0)


def train_and_save_models(
    metal: str = "gold",
    horizons: list[int] | None = None,
    n_splits: int = 8,
    min_train_days: int = 1260,
    gap_days: int = 21,
    model_name: str | None = None,
) -> dict[str, Any]:
    """Train models for all ablation configs and save to disk.

    Returns:
        Dict with model paths and metadata
    """
    cfg = load_config()
    horizons = horizons or cfg["forecast"]["horizons_days"]
    history_start = cfg["history_start"]
    sideways_threshold = cfg["forecast"]["sideways_threshold"]

    # Load all historical data
    metals_df = fetch_metals(history_start)
    market_df = fetch_market_context(history_start)

    prices_df = pd.concat([metals_df, market_df], axis=1)
    tech_features = technical_features(prices_df, metal)

    if "gold_close" in prices_df.columns and "silver_close" in prices_df.columns:
        tech_features["mkt_gsr"] = gold_silver_ratio(prices_df)

    # Macro
    macro_df = None
    try:
        macro_df = fetch_macro(history_start)
    except RuntimeError:
        pass

    # Planetary
    p_cfg = cfg["planetary"]
    end_date = (pd.Timestamp.now(tz="UTC") + pd.Timedelta(days=60)).strftime("%Y-%m-%d")
    pln_df = daily_features(
        history_start, end_date,
        sidereal=p_cfg["sidereal"],
        ayanamsa=p_cfg["ayanamsa"]
    )

    # Build full table
    table = build_table(tech_features, macro_df, pln_df, lag_days=1)

    # Add targets for each horizon
    close_col = f"{metal}_close"
    for h in horizons:
        table = add_targets(table, close_col, [h], sideways_threshold)

    # Train models for each horizon and ablation config
    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    model_name = model_name or f"{metal}_models"
    model_path = MODEL_DIR / model_name
    model_path.mkdir(parents=True, exist_ok=True)

    from lightgbm import LGBMClassifier
    from vaultvector.models.validation import walk_forward_splits, directional_accuracy

    results = {}

    for h in horizons:
        target_col = f"target_dir_{h}d"
        if target_col not in table.columns:
            continue

        data = table.dropna(subset=[target_col])
        y = data[target_col].astype(int)

        horizon_results = {}

        for config_name, groups in {
            "market_only": ["market"],
            "market_macro": ["market", "macro"],
            "market_macro_planetary": ["market", "macro", "planetary"],
            "planetary_only": ["planetary"],
        }.items():
            X = select_groups(data, groups).fillna(0)
            if X.shape[1] == 0:
                continue

            # Train on full dataset (not walk-forward) for production model
            model = LGBMClassifier(
                n_estimators=200, learning_rate=0.03, max_depth=4,
                subsample=0.8, colsample_bytree=0.8, verbose=-1
            )
            model.fit(X, y)

            # Save model
            model_file = model_path / f"{config_name}_h{h}d.pkl"
            with open(model_file, "wb") as f:
                pickle.dump({
                    "model": model,
                    "features": list(X.columns),
                    "target": target_col,
                    "horizon": h,
                    "config": config_name,
                    "metal": metal,
                    "trained_at": datetime.now(UTC).isoformat(),
                }, f)

            # Evaluate with walk-forward for reporting
            accs = []
            for tr, te in walk_forward_splits(len(data), n_splits, min_train_days, gap_days):
                eval_model = LGBMClassifier(
                    n_estimators=200, learning_rate=0.03, max_depth=4,
                    subsample=0.8, colsample_bytree=0.8, verbose=-1
                )
                eval_model.fit(X.iloc[tr], y.iloc[tr])
                pred = pd.Series(eval_model.predict(X.iloc[te]), index=y.index[te])
                accs.append(directional_accuracy(y.iloc[te], pred))

            horizon_results[config_name] = {
                "model_path": str(model_file),
                "features": list(X.columns),
                "cv_accuracy_mean": float(np.mean(accs)),
                "cv_accuracy_std": float(np.std(accs)),
            }

        results[f"horizon_{h}d"] = horizon_results

    # Save metadata
    metadata = {
        "metal": metal,
        "horizons": horizons,
        "history_start": history_start,
        "trained_at": datetime.now(UTC).isoformat(),
        "results": results,
    }
    with open(model_path / "metadata.json", "w") as f:
        json.dump(metadata, f, indent=2)

    return metadata


def load_model(metal: str, horizon: int, config: str, model_name: str | None = None) -> dict[str, Any]:
    """Load a trained model from disk."""
    model_name = model_name or f"{metal}_models"
    model_path = MODEL_DIR / model_name / f"{config}_h{horizon}d.pkl"

    if not model_path.exists():
        raise FileNotFoundError(f"Model not found: {model_path}")

    with open(model_path, "rb") as f:
        return pickle.load(f)


def predict_for_date(
    target_date: str,
    metal: str = "gold",
    horizon: int = 5,
    config: str = "market_macro_planetary",
    model_name: str | None = None,
) -> dict[str, Any]:
    """Make a prediction for a specific date using a trained model.

    Args:
        target_date: Date to predict for (YYYY-MM-DD)
        metal: Metal to predict ('gold' or 'silver')
        horizon: Forecast horizon in days
        config: Ablation config to use
        model_name: Model directory name

    Returns:
        Dict with prediction, probabilities, and planetary positions
    """
    # Load model
    model_data = load_model(metal, horizon, config, model_name)
    model = model_data["model"]
    expected_features = model_data["features"]

    # Prepare features for target date
    feature_row = prepare_features_for_date(
        target_date, metal=metal,
        include_market="market" in config,
        include_macro="macro" in config,
        include_planetary="planetary" in config,
    )

    # Ensure we have all expected features
    X = feature_row.reindex(columns=expected_features, fill_value=0)

    # Make prediction
    pred = model.predict(X)[0]
    probs = model.predict_proba(X)[0]
    classes = model.classes_

    # Get planetary positions for the date
    from datetime import datetime
    dt = datetime.strptime(target_date, "%Y-%m-%d").replace(tzinfo=UTC)
    p_cfg = load_config()["planetary"]
    planetary_pos = get_engine().positions(dt, p_cfg["sidereal"], p_cfg["ayanamsa"])

    return {
        "date": target_date,
        "metal": metal,
        "horizon_days": horizon,
        "config": config,
        "prediction": int(pred),  # -1 (down), 0 (sideways), 1 (up)
        "probabilities": {int(c): float(p) for c, p in zip(classes, probs)},
        "prediction_label": {-1: "DOWN", 0: "SIDEWAYS", 1: "UP"}[int(pred)],
        "planetary_positions": {k: {"lon": v["lon"], "sign": get_engine().sign_of(v["lon"]), "retro": v["retro"]}
                                for k, v in planetary_pos.items()},
        "model_info": {
            "trained_at": model_data.get("trained_at"),
            "features_used": len(expected_features),
        },
    }


def batch_predict(
    dates: list[str],
    metal: str = "gold",
    horizon: int = 5,
    config: str = "market_macro_planetary",
    model_name: str | None = None,
) -> list[dict[str, Any]]:
    """Make predictions for multiple dates."""
    return [predict_for_date(d, metal, horizon, config, model_name) for d in dates]


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--train", action="store_true", help="Train and save models")
    parser.add_argument("--predict", type=str, help="Predict for date (YYYY-MM-DD)")
    parser.add_argument("--metal", default="gold", choices=["gold", "silver"])
    parser.add_argument("--horizon", type=int, default=5)
    parser.add_argument("--config", default="market_macro_planetary",
                        choices=["market_only", "market_macro", "market_macro_planetary", "planetary_only"])
    args = parser.parse_args()

    if args.train:
        print(f"Training models for {args.metal}...")
        metadata = train_and_save_models(args.metal)
        print("Training complete!")
        print(json.dumps(metadata, indent=2))
    elif args.predict:
        result = predict_for_date(args.predict, args.metal, args.horizon, args.config)
        print(json.dumps(result, indent=2))
    else:
        parser.print_help()