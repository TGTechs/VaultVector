"""REST API (FastAPI) with date-wise planetary-based predictions."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from vaultvector import __version__
from vaultvector.config import load_config

app = FastAPI(title="VaultVector API", version=__version__)
DISCLAIMER = "Research tool only. Not financial advice. Forecasts are probabilistic."


# ---- Pydantic Models ----

class PlanetaryPosition(BaseModel):
    lon: float
    speed: float
    retro: bool
    sign: Optional[str] = None
    nakshatra: Optional[int] = None


class PlanetaryNowResponse(BaseModel):
    sidereal: bool
    ayanamsa: str
    positions: dict[str, PlanetaryPosition]


class PredictionRequest(BaseModel):
    date: str = Field(..., description="Target date (YYYY-MM-DD)")
    metal: str = Field("gold", description="Metal to predict: gold or silver")
    horizon_days: int = Field(5, description="Forecast horizon in days")
    config: str = Field(
        "market_macro_planetary",
        description="Feature config: market_only, market_macro, market_macro_planetary, planetary_only"
    )


class PredictionResponse(BaseModel):
    date: str
    metal: str
    horizon_days: int
    config: str
    prediction: int
    prediction_label: str
    probabilities: dict[str, float]
    planetary_positions: dict[str, dict]
    model_info: dict
    disclaimer: str = DISCLAIMER


class BatchPredictionRequest(BaseModel):
    dates: list[str] = Field(..., description="List of target dates (YYYY-MM-DD)")
    metal: str = Field("gold", description="Metal to predict: gold or silver")
    horizon_days: int = Field(5, description="Forecast horizon in days")
    config: str = Field("market_macro_planetary", description="Feature config")


class BatchPredictionResponse(BaseModel):
    predictions: list[PredictionResponse]
    disclaimer: str = DISCLAIMER


class TrainRequest(BaseModel):
    metal: str = Field("gold", description="Metal to train for: gold or silver")
    horizons: list[int] = Field([1, 5, 21], description="Forecast horizons")
    n_splits: int = Field(8, description="Walk-forward splits")
    min_train_days: int = Field(1260, description="Minimum training days")
    gap_days: int = Field(21, description="Embargo gap days")


class TrainResponse(BaseModel):
    status: str
    metal: str
    horizons: list[int]
    results: dict
    disclaimer: str = DISCLAIMER


# ---- Endpoints ----

@app.get("/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@app.get("/planetary/now", response_model=PlanetaryNowResponse)
def planetary_now() -> dict:
    """Current planetary positions."""
    try:
        from vaultvector.planetary.engine import positions, get_engine
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f"Planetary features unavailable: {exc}")
    p = load_config()["planetary"]
    pos = positions(datetime.now(UTC), p["sidereal"], p["ayanamsa"])
    engine = get_engine()
    # Add sign and nakshatra
    enriched = {}
    for k, v in pos.items():
        enriched[k] = {
            "lon": v["lon"],
            "speed": v["speed"],
            "retro": v["retro"],
            "sign": engine.sign_of(v["lon"]),
            "nakshatra": engine.nakshatra_index(v["lon"]),
        }
    return {"sidereal": p["sidereal"], "ayanamsa": p["ayanamsa"], "positions": enriched}


@app.get("/planetary/{date}", response_model=PlanetaryNowResponse)
def planetary_for_date(date: str) -> dict:
    """Planetary positions for a specific date."""
    try:
        from vaultvector.planetary.engine import positions, get_engine
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f"Planetary features unavailable: {exc}")
    try:
        dt = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")
    p = load_config()["planetary"]
    pos = positions(dt, p["sidereal"], p["ayanamsa"])
    engine = get_engine()
    enriched = {}
    for k, v in pos.items():
        enriched[k] = {
            "lon": v["lon"],
            "speed": v["speed"],
            "retro": v["retro"],
            "sign": engine.sign_of(v["lon"]),
            "nakshatra": engine.nakshatra_index(v["lon"]),
        }
    return {"sidereal": p["sidereal"], "ayanamsa": p["ayanamsa"], "positions": enriched}


@app.post("/predict", response_model=PredictionResponse)
def predict(request: PredictionRequest) -> dict:
    """Make a date-wise prediction based on planetary positions and market features."""
    try:
        from vaultvector.models.predict import predict_for_date
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f"Prediction service unavailable: {exc}")

    # Validate date
    try:
        datetime.strptime(request.date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")

    # Validate metal
    if request.metal not in ("gold", "silver"):
        raise HTTPException(status_code=400, detail="Metal must be 'gold' or 'silver'")

    # Validate config
    valid_configs = ["market_only", "market_macro", "market_macro_planetary", "planetary_only"]
    if request.config not in valid_configs:
        raise HTTPException(status_code=400, detail=f"Invalid config. Must be one of: {valid_configs}")

    try:
        result = predict_for_date(
            request.date,
            metal=request.metal,
            horizon=request.horizon_days,
            config=request.config,
        )
        return result
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"Model not trained. Train first: {exc}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Prediction failed: {exc}")


@app.post("/predict/batch", response_model=BatchPredictionResponse)
def predict_batch(request: BatchPredictionRequest) -> dict:
    """Make predictions for multiple dates."""
    try:
        from vaultvector.models.predict import batch_predict
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f"Prediction service unavailable: {exc}")

    # Validate dates
    for d in request.dates:
        try:
            datetime.strptime(d, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid date format: {d}. Use YYYY-MM-DD")

    if request.metal not in ("gold", "silver"):
        raise HTTPException(status_code=400, detail="Metal must be 'gold' or 'silver'")

    valid_configs = ["market_only", "market_macro", "market_macro_planetary", "planetary_only"]
    if request.config not in valid_configs:
        raise HTTPException(status_code=400, detail=f"Invalid config. Must be one of: {valid_configs}")

    try:
        results = batch_predict(
            request.dates,
            metal=request.metal,
            horizon=request.horizon_days,
            config=request.config,
        )
        return {"predictions": results}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"Model not trained. Train first: {exc}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Batch prediction failed: {exc}")


@app.post("/train", response_model=TrainResponse)
def train(request: TrainRequest) -> dict:
    """Train models for all ablation configs and horizons."""
    try:
        from vaultvector.models.predict import train_and_save_models
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f"Training service unavailable: {exc}")

    if request.metal not in ("gold", "silver"):
        raise HTTPException(status_code=400, detail="Metal must be 'gold' or 'silver'")

    try:
        metadata = train_and_save_models(
            metal=request.metal,
            horizons=request.horizons,
            n_splits=request.n_splits,
            min_train_days=request.min_train_days,
            gap_days=request.gap_days,
        )
        return {"status": "success", "metal": request.metal, "horizons": request.horizons, "results": metadata}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Training failed: {exc}")


# Legacy endpoint
@app.get("/forecast/{metal}")
def forecast(metal: str, horizon_days: int = 5) -> dict:
    """Legacy forecast endpoint - returns model status."""
    return {
        "metal": metal,
        "horizon_days": horizon_days,
        "status": "model_not_trained" if not _models_exist(metal) else "trained",
        "disclaimer": DISCLAIMER,
        "note": "Use POST /predict for date-wise predictions"
    }


def _models_exist(metal: str) -> bool:
    from vaultvector.config import data_dir
    model_dir = data_dir("models") / f"{metal}_models"
    return model_dir.exists() and any(model_dir.glob("*.pkl"))