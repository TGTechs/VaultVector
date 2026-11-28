"""VaultVector Web UI — FastAPI + Jinja2 templates + Chart.js.

A modern web interface for gold/silver price forecasting with market, macro,
and planetary features. Replaces the Streamlit dashboard.
"""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from vaultvector import __version__
from vaultvector.config import load_config
from vaultvector.models.predict import predict_for_date

from .data import (
    metals,
    market_context,
    macro,
    planetary,
    live_planetary_positions,
)

WEB_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(WEB_DIR / "templates"))

app = FastAPI(title="VaultVector Web UI", version=__version__)
app.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")

DISCLAIMER = "Research tool only. Not financial advice. Forecasts are probabilistic."
CFG = load_config()
METALS_CFG = CFG["metals"]
PLANETARY_CFG = CFG["planetary"]
AVAILABLE_CONFIGS = ["market_only", "market_macro", "market_macro_planetary", "planetary_only"]
CONFIG_LABELS = {
    "market_only": "Market Technicals Only",
    "market_macro": "Market + Macro (News/Economy)",
    "market_macro_planetary": "Market + Macro + Planetary",
    "planetary_only": "Planetary Only",
}

# --- WebSocket Connection Manager ---
class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []
        self.price_cache: dict[str, list[dict]] = {"gold": [], "silver": []}
        self.max_cache = 500

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        for conn in self.active_connections[:]:
            try:
                await conn.send_json(message)
            except Exception:
                self.disconnect(conn)

    def add_price(self, metal: str, price_data: dict):
        if metal in self.price_cache:
            self.price_cache[metal].append(price_data)
            if len(self.price_cache[metal]) > self.max_cache:
                self.price_cache[metal] = self.price_cache[metal][-self.max_cache:]

manager = ConnectionManager()


async def price_stream_task():
    """Background task to fetch live prices and broadcast via WebSocket."""
    import yfinance as yf
    import asyncio

    tickers = {k: v["spot"] for k, v in METALS_CFG.items()}

    while True:
        try:
            for metal, ticker in tickers.items():
                try:
                    # Get latest price
                    t = yf.Ticker(ticker)
                    hist = t.history(period="1d", interval="1m")
                    if not hist.empty:
                        latest = hist.iloc[-1]
                        price_data = {
                            "metal": metal,
                            "time": int(latest.name.timestamp()),
                            "open": float(latest["Open"]),
                            "high": float(latest["High"]),
                            "low": float(latest["Low"]),
                            "close": float(latest["Close"]),
                            "volume": int(latest["Volume"]),
                        }
                        manager.add_price(metal, price_data)
                        await manager.broadcast({"type": "price_update", "data": price_data})
                except Exception as e:
                    pass  # Skip ticker errors

            # Also broadcast planetary positions every minute
            try:
                from vaultvector.planetary.engine import get_engine
                from vaultvector.config import load_config
                p_cfg = load_config()["planetary"]
                pos = get_engine().positions(datetime.now(UTC), p_cfg["sidereal"], p_cfg["ayanamsa"])
                planetary_data = {
                    k: {"lon": round(v["lon"], 2), "sign": int(v["lon"] // 30), "retro": v["retro"]}
                    for k, v in pos.items()
                }
                await manager.broadcast({"type": "planetary_update", "data": planetary_data})
            except Exception:
                pass

        except Exception:
            pass

        await asyncio.sleep(60)  # Update every minute


@app.on_event("startup")
async def startup_event():
    import asyncio
    asyncio.create_task(price_stream_task())


# ---------- Helpers ----------

def _df_to_records(df: pd.DataFrame | None, max_rows: int = 500) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    df = df.tail(max_rows).reset_index()
    return df.to_dict(orient="records")


def _get_latest_price(df: pd.DataFrame, metal: str) -> float | None:
    col = f"{metal}_close"
    if col in df.columns:
        vals = df[col].dropna()
        if len(vals) > 0:
            return float(vals.iloc[-1])
    return None


def _prepare_chart_data(df: pd.DataFrame | None, metal: str) -> dict[str, Any]:
    """Prepare time series data for Chart.js."""
    if df is None or df.empty:
        return {"labels": [], "datasets": []}

    col = f"{metal}_close"
    if col not in df.columns:
        return {"labels": [], "datasets": []}

    clean = df[col].dropna()
    labels = clean.index.strftime("%Y-%m-%d").tolist()
    data = clean.tolist()

    return {
        "labels": labels,
        "datasets": [{
            "label": METALS_CFG[metal]["label"],
            "data": data,
            "borderColor": "#d4af37" if metal == "gold" else "#c0c0c0",
            "backgroundColor": "rgba(212, 175, 55, 0.1)" if metal == "gold" else "rgba(192, 192, 192, 0.1)",
            "fill": True,
            "tension": 0.1,
            "pointRadius": 0,
        }]
    }


# ---------- HTML Routes ----------

def _planetary_config():
    """Simple planetary config for templates."""
    return {
        "sidereal": PLANETARY_CFG.get("sidereal", True),
        "ayanamsa": PLANETARY_CFG.get("ayanamsa", "lahiri"),
        "bodies": ", ".join(PLANETARY_CFG.get("bodies", [])),
    }

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """Home dashboard with overview stats and quick links."""
    metals_df = metals()
    pln_df = planetary()

    stats = {}
    if metals_df is not None and not metals_df.empty:
        for metal in ["gold", "silver"]:
            price = _get_latest_price(metals_df, metal)
            if price:
                stats[metal] = {
                    "label": METALS_CFG[metal]["label"],
                    "price": round(price, 2),
                    "days": len(metals_df),
                }

    context = {
        "request": request,
        "title": "VaultVector",
        "version": __version__,
        "disclaimer": DISCLAIMER,
        "stats": stats,
        "planetary_available": pln_df is not None and not pln_df.empty,
        "planetary_rows": len(pln_df) if pln_df is not None else 0,
        "planetary_config": _planetary_config(),
        "nav_active": "home",
    }
    return templates.TemplateResponse(request, "index.html", context)


@app.get("/prices/{metal}", response_class=HTMLResponse)
async def prices_page(request: Request, metal: str):
    """Price chart page for a specific metal."""
    if metal not in METALS_CFG:
        raise HTTPException(status_code=404, detail=f"Unknown metal: {metal}")

    metals_df = metals()
    chart_data = _prepare_chart_data(metals_df, metal)
    latest_price = _get_latest_price(metals_df, metal) if metals_df is not None else None

    context = {
        "request": request,
        "title": f"{METALS_CFG[metal]['label']} Prices",
        "version": __version__,
        "disclaimer": DISCLAIMER,
        "metal": metal,
        "metal_label": METALS_CFG[metal]["label"],
        "latest_price": round(latest_price, 2) if latest_price else None,
        "chart_data": chart_data,
        "nav_active": "prices",
    }
    return templates.TemplateResponse(request, "prices.html", context)


@app.get("/planetary", response_class=HTMLResponse)
async def planetary_page(request: Request):
    """Current and historical planetary positions."""
    live_positions = live_planetary_positions()
    pln_df = planetary()

    context = {
        "request": request,
        "title": "Planetary Positions",
        "version": __version__,
        "disclaimer": DISCLAIMER,
        "live_positions": live_positions,
        "pln_config": _planetary_config(),
        "pln_available": pln_df is not None and not pln_df.empty,
        "pln_rows": len(pln_df) if pln_df is not None else 0,
        "pln_columns": list(pln_df.columns) if pln_df is not None else [],
        "nav_active": "planetary",
    }
    return templates.TemplateResponse(request, "planetary.html", context)


@app.get("/forecast", response_class=HTMLResponse)
async def forecast_page(request: Request, metal: str = "gold", horizon: int = 5):
    """Forecast page with ablation results overview."""
    if metal not in METALS_CFG:
        raise HTTPException(status_code=404, detail=f"Unknown metal: {metal}")

    horizons = CFG["forecast"]["horizons_days"]
    today = datetime.now(UTC).strftime("%Y-%m-%d")

    context = {
        "request": request,
        "title": f"{METALS_CFG[metal]['label']} Forecast",
        "version": __version__,
        "disclaimer": DISCLAIMER,
        "metal": metal,
        "metal_label": METALS_CFG[metal]["label"],
        "horizon": horizon,
        "horizons": horizons,
        "today": today,
        "METALS_CFG": METALS_CFG,
        "nav_active": "forecast",
    }
    return templates.TemplateResponse(request, "forecast.html", context)


@app.get("/forecast/{metal}", response_class=HTMLResponse)
async def forecast_metal_page(request: Request, metal: str):
    """Redirect to forecast page with metal param."""
    return await forecast_page(request, metal)


# ---------- JSON API Endpoints ----------

@app.get("/api/health")
def api_health():
    return {"status": "ok", "version": __version__}


@app.websocket("/ws/live")
async def websocket_live(websocket: WebSocket):
    """WebSocket endpoint for live price and planetary updates."""
    await manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()  # Keep connection alive
            # Echo back for heartbeat
            await websocket.send_json({"type": "heartbeat", "data": "ok"})
    except WebSocketDisconnect:
        manager.disconnect(websocket)


@app.get("/api/planetary/now")
def api_planetary_now():
    pos = live_planetary_positions()
    if pos is None:
        raise HTTPException(status_code=503, detail="Planetary features unavailable (pyswisseph not installed)")
    return {"sidereal": PLANETARY_CFG["sidereal"], "ayanamsa": PLANETARY_CFG["ayanamsa"], "positions": pos}


@app.get("/api/metals/latest/{metal}")
def api_metal_latest(metal: str):
    """Get the latest price quote for a metal."""
    if metal not in METALS_CFG:
        raise HTTPException(status_code=404, detail=f"Unknown metal: {metal}")

    df = metals()
    if df is None or df.empty:
        return {"metal": metal, "price": None, "message": "No data available"}

    col = f"{metal}_close"
    if col not in df.columns:
        return {"metal": metal, "price": None}

    latest_idx = df[col].dropna().index[-1]
    latest_close = float(df[col].loc[latest_idx])
    latest_open = float(df[f"{metal}_open"].loc[latest_idx])
    latest_high = float(df[f"{metal}_high"].loc[latest_idx])
    latest_low = float(df[f"{metal}_low"].loc[latest_idx])
    latest_vol = int(df[f"{metal}_volume"].loc[latest_idx])

    change = latest_close - latest_open
    change_pct = (change / latest_open) * 100 if latest_open > 0 else 0

    return {
        "metal": metal,
        "price": round(latest_close, 2),
        "open": round(latest_open, 2),
        "high": round(latest_high, 2),
        "low": round(latest_low, 2),
        "change": round(change, 2),
        "change_pct": round(change_pct, 2),
        "volume": latest_vol,
        "date": latest_idx.strftime("%Y-%m-%d %H:%M:%S"),
    }


@app.get("/api/metals/{metal}")
def api_metal_prices(metal: str, limit: int = Query(500, ge=1, le=5000)):
    if metal not in METALS_CFG:
        raise HTTPException(status_code=404, detail=f"Unknown metal: {metal}")

    df = metals()
    if df is None or df.empty:
        return {"metal": metal, "data": [], "message": "No data available. Run `make ingest`."}

    col = f"{metal}_close"
    if col not in df.columns:
        return {"metal": metal, "data": [], "message": f"Column {col} not found"}

    clean = df[col].dropna().tail(limit)
    data = []
    for idx, val in clean.items():
        data.append({
            "date": idx.strftime("%Y-%m-%d"),
            "open": round(float(df[f"{metal}_open"].loc[idx]), 2),
            "high": round(float(df[f"{metal}_high"].loc[idx]), 2),
            "low": round(float(df[f"{metal}_low"].loc[idx]), 2),
            "close": round(float(val), 2),
            "volume": int(df[f"{metal}_volume"].loc[idx]),
        })
    return {"metal": metal, "data": data, "latest": data[-1] if data else None}


@app.get("/api/metals")
def api_all_metals(limit: int = Query(500, ge=1, le=5000)):
    df = metals()
    if df is None or df.empty:
        return {"data": {}, "message": "No data available. Run `make ingest`."}

    result = {}
    for metal in METALS_CFG:
        col = f"{metal}_close"
        if col in df.columns:
            clean = df[col].dropna().tail(limit)
            result[metal] = [{"date": idx.strftime("%Y-%m-%d"), "price": round(float(val), 2)}
                             for idx, val in clean.items()]
    return {"data": result}


@app.get("/api/planetary/features")
def api_planetary_features(limit: int = Query(100, ge=1, le=2000)):
    df = planetary()
    if df is None or df.empty:
        return {"data": [], "message": "No planetary features available. Run `make ingest`."}

    clean = df.tail(limit).reset_index()
    return {"data": clean.to_dict(orient="records"), "columns": list(df.columns)}


@app.get("/api/forecast/{metal}")
def api_forecast(
    metal: str,
    horizon_days: int = Query(5, ge=1, le=21),
    config: str = Query("market_macro_planetary", description="Model config to use"),
    date: str = Query(None, description="Date to predict for (YYYY-MM-DD), defaults to latest available"),
):
    if metal not in METALS_CFG:
        raise HTTPException(status_code=404, detail=f"Unknown metal: {metal}")
    if config not in AVAILABLE_CONFIGS:
        raise HTTPException(status_code=400, detail=f"Invalid config. Choose from: {AVAILABLE_CONFIGS}")

    # Default to latest available date if not specified
    if date is None:
        df = metals()
        if df is not None and not df.empty:
            date = df.index[-1].strftime("%Y-%m-%d")
        else:
            date = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d")

    try:
        result = predict_for_date(date, metal=metal, horizon=horizon_days, config=config)
        result["disclaimer"] = DISCLAIMER
        return result
    except FileNotFoundError:
        return {
            "metal": metal,
            "horizon_days": horizon_days,
            "config": config,
            "status": "model_not_trained",
            "disclaimer": DISCLAIMER,
            "message": f"Model '{config}_h{horizon_days}d' not found for {metal}. Run training first.",
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Prediction error: {str(e)}")


@app.get("/api/forecast/{metal}/compare")
def api_forecast_compare(
    metal: str,
    horizon_days: int = Query(5, ge=1, le=21),
    date: str = Query(None, description="Date to predict for (YYYY-MM-DD)"),
):
    """Compare predictions across all ablation configs."""
    if metal not in METALS_CFG:
        raise HTTPException(status_code=404, detail=f"Unknown metal: {metal}")

    if date is None:
        df = metals()
        if df is not None and not df.empty:
            date = df.index[-1].strftime("%Y-%m-%d")
        else:
            date = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d")

    results = {}
    for config in AVAILABLE_CONFIGS:
        try:
            pred = predict_for_date(date, metal=metal, horizon=horizon_days, config=config)
            results[config] = {
                "label": CONFIG_LABELS[config],
                "prediction": pred["prediction"],
                "prediction_label": pred["prediction_label"],
                "probabilities": pred["probabilities"],
                "features_used": pred["model_info"]["features_used"],
            }
        except FileNotFoundError:
            results[config] = {
                "label": CONFIG_LABELS[config],
                "status": "model_not_trained",
            }
        except Exception as e:
            results[config] = {
                "label": CONFIG_LABELS[config],
                "error": str(e),
            }

    return {
        "metal": metal,
        "horizon_days": horizon_days,
        "date": date,
        "configs": results,
        "disclaimer": DISCLAIMER,
    }


# Single WebSocket endpoint for live updates
@app.websocket("/ws/live")
async def websocket_live(websocket: WebSocket):
    """WebSocket endpoint for live price and planetary updates."""
    await manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()  # Keep connection alive
            # Echo back for heartbeat
            await websocket.send_json({"type": "heartbeat", "data": "ok"})
    except WebSocketDisconnect:
        manager.disconnect(websocket)


@app.get("/live/{metal}", response_class=HTMLResponse)
async def live_page(request: Request, metal: str = "gold"):
    """Live trading page with TradingView-style chart and planetary prediction."""
    if metal not in METALS_CFG:
        raise HTTPException(status_code=404, detail=f"Unknown metal: {metal}")

    horizons = CFG["forecast"]["horizons_days"]

    context = {
        "request": request,
        "title": f"Live — {METALS_CFG[metal]['label']}",
        "version": __version__,
        "disclaimer": DISCLAIMER,
        "metal": metal,
        "metal_label": METALS_CFG[metal]["label"],
        "horizon": 30,
        "horizons": horizons,
        "METALS_CFG": METALS_CFG,
        "nav_active": "live",
    }
    return templates.TemplateResponse(request, "live.html", context)


@app.get("/api/stats")
def api_stats():
    df = metals()
    pln = planetary()
    mkt = market_context()
    mac = macro()

    stats = {
        "metals": {},
        "planetary": {"available": pln is not None and not pln.empty, "rows": len(pln) if pln is not None else 0},
        "market_context": {"available": mkt is not None and not mkt.empty, "rows": len(mkt) if mkt is not None else 0},
        "macro": {"available": mac is not None and not mac.empty, "rows": len(mac) if mac is not None else 0},
    }

    if df is not None and not df.empty:
        for metal in METALS_CFG:
            price = _get_latest_price(df, metal)
            if price:
                stats["metals"][metal] = {
                    "label": METALS_CFG[metal]["label"],
                    "latest_price": round(price, 2),
                    "days": len(df),
                }

    return stats


# ---------- Run directly ----------

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("vaultvector.web.main:app", host="0.0.0.0", port=8000, reload=True)