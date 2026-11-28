"""Daily pipeline: ingest prices + macro + NSE, compute planetary features, store parquet."""
from __future__ import annotations

import asyncio
import pandas as pd

from vaultvector.config import data_dir, load_config
from vaultvector.ingestion.prices import fetch_market_context, fetch_metals, save_raw
from vaultvector.ingestion.nse import NSEDataService, create_nse_service


def run() -> None:
    cfg = load_config()
    start = cfg["history_start"]

    # Metals (Gold, Silver)
    save_raw(fetch_metals(start), "metals")

    # Market context (Yahoo Finance tickers)
    save_raw(fetch_market_context(start), "market_context")

    # Macro (FRED)
    try:
        from vaultvector.ingestion.macro import fetch_macro
        save_raw(fetch_macro(start), "macro")
    except RuntimeError as exc:
        print(f"Skipping macro: {exc}")

    # NSE Data (India)
    try:
        nse_data = run_nse_ingestion(start)
        if nse_data is not None:
            for name, df in nse_data.items():
                if df is not None and not df.empty:
                    save_raw(df, f"nse_{name}")
    except Exception as exc:
        print(f"Skipping NSE data: {exc}")

    # Planetary features
    try:
        from vaultvector.planetary.ephemeris import daily_features
        end = (pd.Timestamp.now(tz="UTC") + pd.Timedelta(days=60)).strftime("%Y-%m-%d")
        p = cfg["planetary"]
        pln = daily_features(start, end, sidereal=p["sidereal"], ayanamsa=p["ayanamsa"])
        pln.to_parquet(data_dir("processed") / "planetary.parquet")
    except ImportError as exc:
        print(f"Skipping planetary features: {exc}")


def run_nse_ingestion(start: str) -> dict[str, pd.DataFrame] | None:
    """Run NSE data ingestion asynchronously."""
    try:
        return asyncio.run(_run_nse_async(start))
    except RuntimeError:
        # Already in event loop
        loop = asyncio.new_event_loop()
        return loop.run_until_complete(_run_nse_async(start))


async def _run_nse_async(start: str) -> dict[str, pd.DataFrame] | None:
    """Async NSE data ingestion."""
    try:
        # Initialize NSE data service
        # Use MCP if configured, otherwise public API + yfinance fallback
        cfg = load_config()
        mcp_api_key = cfg.get("nse_mcp", {}).get("api_key")
        mcp_api_secret = cfg.get("nse_mcp", {}).get("api_secret")
        mcp_endpoint = cfg.get("nse_mcp", {}).get("endpoint", "https://api.nseindia.com/mcp")

        async with NSEDataService(
            mcp_api_key=mcp_api_key,
            mcp_api_secret=mcp_api_secret,
            mcp_endpoint=mcp_endpoint,
        ) as nse:
            results = {}

            # Fetch indices
            print("Fetching NSE indices...")
            indices = await nse.get_indices()
            if indices:
                df = pd.DataFrame(indices)
                results["indices"] = df
                print(f"  Fetched {len(indices)} indices")

            # Fetch market status
            status = await nse.get_market_status()
            if status:
                # market_status is a nested dict; flatten key fields
                status_rows = []
                for entry in status.get("marketState", []):
                    status_rows.append({
                        "market": entry.get("market"),
                        "status": entry.get("marketStatus"),
                        "trade_date": entry.get("tradeDate"),
                        "index": entry.get("index"),
                        "last": entry.get("last"),
                        "variation": entry.get("variation"),
                        "percent_change": entry.get("percentChange"),
                    })
                results["market_status"] = pd.DataFrame(status_rows)

            # Fetch historical data for key symbols
            symbols = ["nifty", "banknifty", "RELIANCE", "TCS", "HDFCBANK", "ICICIBANK"]
            for symbol in symbols:
                try:
                    df = await nse.get_historical(symbol, start, interval="1d")
                    if df is not None and not df.empty:
                        results[f"equity_{symbol}"] = df
                        print(f"  Fetched {symbol}: {len(df)} rows")
                except Exception as e:
                    print(f"  Failed to fetch {symbol}: {e}")

            # Fetch F&O data for liquid symbols
            fno_symbols = ["NIFTY", "BANKNIFTY", "RELIANCE", "TCS", "HDFCBANK"]
            for symbol in fno_symbols:
                try:
                    quote = await nse.get_fno_quote(symbol)
                    if quote:
                        results.setdefault("fno_quotes", []).append({
                            "symbol": symbol,
                            **quote.__dict__
                        })
                except Exception as e:
                    print(f"  Failed F&O quote for {symbol}: {e}")

            return results

    except Exception as e:
        print(f"NSE ingestion failed: {e}")
        return None


try:  # optional Prefect wrapper for scheduling
    from prefect import flow

    @flow(name="vaultvector-daily")
    def daily_flow() -> None:
        run()
except ImportError:  # Prefect not installed
    daily_flow = run


if __name__ == "__main__":
    run()