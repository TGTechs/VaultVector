"""
NSE (National Stock Exchange of India) Data Integration Module.

Supports multiple data sources with a unified interface:
1. NSE MCP (Market Data Platform) - Official NSE data feed (requires subscription)
2. NSE Public APIs - Unofficial but functional endpoints
3. yfinance - Fallback for indices and major stocks
4. Third-party providers - TrueData, Upstox, Kite Connect (pluggable)
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, UTC
from decimal import Decimal
from enum import Enum
from typing import Any, Literal

import aiohttp
import pandas as pd
import yfinance as yf

from vaultvector.config import load_config
from vaultvector.ingestion.base import DataSource, standardize

logger = logging.getLogger(__name__)

# ============================================
# Data Models
# ============================================

class NSESegment(str, Enum):
    """NSE market segments."""
    EQUITY = "EQUITY"
    DERIVATIVES = "DERIVATIVES"
    CURRENCY = "CURRENCY"
    COMMODITY = "COMMODITY"
    DEBT = "DEBT"
    MF = "MF"  # Mutual Funds


class NSEInterval(str, Enum):
    """NSE supported intervals."""
    TICK = "tick"
    SEC_1 = "1s"
    MIN_1 = "1m"
    MIN_5 = "5m"
    MIN_15 = "15m"
    MIN_30 = "30m"
    HOUR_1 = "1h"
    DAY_1 = "1d"
    WEEK_1 = "1w"
    MONTH_1 = "1M"


@dataclass
class NSESymbol:
    """NSE symbol metadata."""
    symbol: str
    name: str
    segment: NSESegment
    series: str = "EQ"
    isin: str | None = None
    lot_size: int = 1
    tick_size: float = 0.05
    exchange: str = "NSE"


@dataclass
class NSEQuote:
    """Real-time quote from NSE."""
    symbol: str
    last_price: float
    change: float
    change_pct: float
    open: float
    high: float
    low: float
    close: float
    volume: int
    value: float  # Total traded value
    oi: int | None = None  # Open interest for derivatives
    timestamp: datetime | None = None
    bids: list[tuple[float, int]] | None = None  # [(price, qty), ...]
    asks: list[tuple[float, int]] | None = None


# ============================================
# Base NSE Data Source
# ============================================

class NSEBaseSource(DataSource):
    """Base class for NSE data sources."""

    name = "nse"
    BASE_URL = "https://www.nseindia.com"
    API_BASE = "https://www.nseindia.com/api"

    def __init__(
        self,
        symbols: dict[str, str],
        rate_limit: float = 1.0,  # requests per second
        timeout: int = 30,
    ):
        self.symbols = symbols
        self.rate_limit = rate_limit
        self.timeout = timeout
        self._session: aiohttp.ClientSession | None = None
        self._last_request = 0.0
        self._headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.nseindia.com/",
            "Origin": "https://www.nseindia.com",
        }

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            self._session = aiohttp.ClientSession(
                headers=self._headers,
                timeout=timeout,
                cookie_jar=aiohttp.CookieJar(unsafe=True),
            )
            # Prime session with NSE cookies
            await self._prime_session()
        return self._session

    async def _prime_session(self):
        """Visit NSE homepage to get required cookies."""
        try:
            session = await self._get_session()
            async with session.get(self.BASE_URL) as resp:
                await resp.text()
            await asyncio.sleep(0.5)  # Rate limit
        except Exception as e:
            logger.warning(f"Failed to prime NSE session: {e}")

    async def _rate_limit(self):
        elapsed = time.time() - self._last_request
        if elapsed < (1.0 / self.rate_limit):
            await asyncio.sleep((1.0 / self.rate_limit) - elapsed)
        self._last_request = time.time()

    async def _request(self, endpoint: str, params: dict | None = None) -> dict | None:
        await self._rate_limit()
        session = await self._get_session()
        url = f"{self.API_BASE}{endpoint}"

        try:
            async with session.get(url, params=params) as resp:
                if resp.status == 401 or resp.status == 403:
                    # Re-prime session and retry once
                    await self._prime_session()
                    await asyncio.sleep(0.5)
                    async with session.get(url, params=params) as retry_resp:
                        if retry_resp.status == 200:
                            return await retry_resp.json()
                        return None
                elif resp.status == 200:
                    return await resp.json()
                else:
                    logger.warning(f"NSE API error {resp.status}: {url}")
                    return None
        except Exception as e:
            logger.error(f"NSE request failed: {url} - {e}")
            return None

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()


# ============================================
# NSE Public API Source (Unofficial)
# ============================================

class NSEPublicSource(NSEBaseSource):
    """
    NSE Public API integration (unofficial endpoints).
    Endpoints discovered from NSE website network traffic.
    """

    def __init__(self, symbols: dict[str, str], **kwargs):
        super().__init__(symbols, **kwargs)
        # Map our symbols to NSE symbols
        self.nse_symbol_map = {k: v for k, v in symbols.items()}

    async def fetch_quote(self, symbol: str) -> NSEQuote | None:
        """Fetch real-time quote for a symbol."""
        nse_symbol = self.nse_symbol_map.get(symbol, symbol)
        # NSE expects symbols without .NS suffix for equity quotes
        if nse_symbol.endswith(".NS"):
            nse_symbol = nse_symbol[:-3]
        data = await self._request(f"/quote-equity", {"symbol": nse_symbol})
        if not data:
            return None

        try:
            quote_data = data.get("data", [{}])[0] if isinstance(data.get("data"), list) else data.get("data", {})
            return NSEQuote(
                symbol=symbol,
                last_price=float(quote_data.get("lastPrice", 0)),
                change=float(quote_data.get("change", 0)),
                change_pct=float(quote_data.get("pChange", 0)),
                open=float(quote_data.get("open", 0)),
                high=float(quote_data.get("dayHigh", 0)),
                low=float(quote_data.get("dayLow", 0)),
                close=float(quote_data.get("previousClose", 0)),
                volume=int(quote_data.get("totalTradedVolume", 0)),
                value=float(quote_data.get("totalTradedValue", 0)),
                oi=quote_data.get("openInterest"),
                timestamp=datetime.now(UTC),
            )
        except Exception as e:
            logger.error(f"Failed to parse NSE quote for {symbol}: {e}")
            return None

    async def fetch_historical(
        self,
        symbol: str,
        from_date: str,
        to_date: str,
        interval: str = "1d",
    ) -> pd.DataFrame | None:
        """Fetch historical data for a symbol."""
        nse_symbol = self.nse_symbol_map.get(symbol, symbol)

        # Convert interval to NSE format
        interval_map = {
            "1d": "day",
            "1w": "week",
            "1M": "month",
            "1h": "1hour",
            "15m": "15minute",
            "5m": "5minute",
        }
        nse_interval = interval_map.get(interval, "day")

        endpoint = f"/historical/cm/equity"
        params = {
            "symbol": nse_symbol,
            "series": "['EQ']",
            "from": from_date,
            "to": to_date,
        }

        data = await self._request(endpoint, params)
        if not data:
            return None

        try:
            records = data.get("data", [])
            if not records:
                return pd.DataFrame()

            df = pd.DataFrame(records)
            # Standardize column names
            col_map = {
                "CH_TIMESTAMP": "time",
                "CH_OPENING_PRICE": "open",
                "CH_TRADE_HIGH_PRICE": "high",
                "CH_TRADE_LOW_PRICE": "low",
                "CH_CLOSING_PRICE": "close",
                "CH_TOT_TRADED_QTY": "volume",
                "CH_TOT_TRADED_VAL": "value",
            }
            df = df.rename(columns=col_map)
            df["time"] = pd.to_datetime(df["time"])
            df = df.set_index("time")
            df = df[["open", "high", "low", "close", "volume"]].astype(float)
            return standardize(df, self.name)
        except Exception as e:
            logger.error(f"Failed to parse NSE historical for {symbol}: {e}")
            return None

    async def fetch_derivatives_quote(self, symbol: str, expiry: str | None = None) -> NSEQuote | None:
        """Fetch F&O quote."""
        nse_symbol = self.nse_symbol_map.get(symbol, symbol)
        params = {"symbol": nse_symbol}
        if expiry:
            params["expiryDate"] = expiry

        data = await self._request("/quote-derivative", params)
        if not data:
            return None

        try:
            d = data.get("data", {})
            return NSEQuote(
                symbol=symbol,
                last_price=float(d.get("lastPrice", 0)),
                change=float(d.get("change", 0)),
                change_pct=float(d.get("pChange", 0)),
                open=float(d.get("openPrice", 0)),
                high=float(d.get("highPrice", 0)),
                low=float(d.get("lowPrice", 0)),
                close=float(d.get("prevClose", 0)),
                volume=int(d.get("totalTradedVolume", 0)),
                value=float(d.get("totalTradedValue", 0)),
                oi=int(d.get("openInterest", 0)) if d.get("openInterest") else None,
                timestamp=datetime.now(UTC),
            )
        except Exception as e:
            logger.error(f"Failed to parse NSE derivative quote: {e}")
            return None

    async def fetch_option_chain(self, symbol: str, expiry: str | None = None) -> dict | None:
        """Fetch option chain for a symbol."""
        nse_symbol = self.nse_symbol_map.get(symbol, symbol)
        params = {"symbol": nse_symbol}
        if expiry:
            params["expiryDate"] = expiry
        return await self._request("/option-chain-equities", params)

    async def fetch_indices(self) -> list[dict]:
        """Fetch all NSE indices."""
        data = await self._request("/allIndices", {})
        if not data:
            return []
        return data.get("data", [])

    async def fetch_market_status(self) -> dict | None:
        """Fetch market status (open/closed/pre-open)."""
        return await self._request("/marketStatus", {})

    def fetch(self, start: str, end: str | None = None) -> pd.DataFrame:
        """Sync fetch for base DataSource interface."""
        # This is a placeholder - use async methods instead
        return pd.DataFrame()


# ============================================
# NSE MCP Source (Official Market Data Platform)
# ============================================

class NSEMCPAuth:
    """Authentication handler for NSE MCP."""

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        base_url: str = "https://api.nseindia.com/mcp",
    ):
        self.api_key = api_key
        self.api_secret = api_secret
        self.base_url = base_url
        self.access_token: str | None = None
        self.token_expiry: float = 0

    async def get_token(self, session: aiohttp.ClientSession) -> str:
        """Get or refresh access token."""
        if self.access_token and time.time() < self.token_expiry - 60:
            return self.access_token

        url = f"{self.base_url}/auth/token"
        auth = aiohttp.BasicAuth(self.api_key, self.api_secret)

        async with session.post(url, auth=auth) as resp:
            if resp.status == 200:
                data = await resp.json()
                self.access_token = data["access_token"]
                self.token_expiry = time.time() + data.get("expires_in", 3600)
                return self.access_token
            else:
                raise RuntimeError(f"MCP auth failed: {resp.status}")

    def get_headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }


class NSEMCPMarketDataSource(NSEBaseSource):
    """
    NSE MCP (Market Data Platform) Official Source.

    Requires NSE MCP subscription with:
    - API Key
    - API Secret
    - MCP Endpoint URL

    Documentation: https://www.nseindia.in/nse-mcp
    """

    def __init__(
        self,
        symbols: dict[str, str],
        api_key: str,
        api_secret: str,
        mcp_endpoint: str = "https://api.nseindia.com/mcp",
        **kwargs,
    ):
        super().__init__(symbols, rate_limit=50.0, **kwargs)  # MCP allows higher rate
        self.auth = NSEMCPAuth(api_key, api_secret, mcp_endpoint)
        self._mcp_session: aiohttp.ClientSession | None = None

    async def _get_mcp_session(self) -> aiohttp.ClientSession:
        if self._mcp_session is None or self._mcp_session.closed:
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            self._mcp_session = aiohttp.ClientSession(timeout=timeout)
        return self._mcp_session

    async def _mcp_request(
        self,
        method: str,
        endpoint: str,
        params: dict | None = None,
        json_data: dict | None = None,
    ) -> dict | None:
        session = await self._get_mcp_session()
        token = await self.auth.get_token(session)
        headers = self.auth.get_headers()

        url = f"{self.auth.base_url}{endpoint}"

        try:
            async with session.request(
                method, url, headers=headers, params=params, json=json_data
            ) as resp:
                if resp.status == 401:
                    # Token expired, force refresh
                    self.auth.access_token = None
                    token = await self.auth.get_token(session)
                    headers = self.auth.get_headers()
                    async with session.request(
                        method, url, headers=headers, params=params, json=json_data
                    ) as retry_resp:
                        if retry_resp.status == 200:
                            return await retry_resp.json()
                        return None
                elif resp.status == 200:
                    return await resp.json()
                else:
                    text = await resp.text()
                    logger.warning(f"MCP API error {resp.status}: {text}")
                    return None
        except Exception as e:
            logger.error(f"MCP request failed: {e}")
            return None

    async def subscribe_market_data(
        self,
        symbols: list[str],
        exchange: str = "NSE",
        segment: str = "EQUITY",
    ) -> str | None:
        """Subscribe to real-time market data via WebSocket."""
        # MCP uses WebSocket for real-time data
        # This returns a subscription ID
        data = await self._mcp_request(
            "POST",
            "/v1/marketdata/subscribe",
            json_data={
                "symbols": symbols,
                "exchange": exchange,
                "segment": segment,
                "fields": ["ltp", "ltq", "bid", "ask", "volume", "oi", "high", "low", "open"],
            },
        )
        return data.get("subscription_id") if data else None

    async def unsubscribe_market_data(self, subscription_id: str) -> bool:
        """Unsubscribe from market data."""
        data = await self._mcp_request(
            "DELETE",
            f"/v1/marketdata/subscribe/{subscription_id}",
        )
        return data.get("success", False) if data else False

    async def fetch_historical(
        self,
        symbol: str,
        from_date: str,
        to_date: str,
        interval: str = "1d",
    ) -> pd.DataFrame | None:
        """Fetch historical data via MCP REST API."""
        params = {
            "symbol": symbol,
            "from": from_date,
            "to": to_date,
            "interval": interval,
        }
        data = await self._mcp_request("GET", "/v1/marketdata/historical", params=params)
        if not data:
            return None

        try:
            df = pd.DataFrame(data.get("data", []))
            if df.empty:
                return pd.DataFrame()

            df["timestamp"] = pd.to_datetime(df["timestamp"])
            df = df.set_index("timestamp")
            return standardize(df, "nse_mcp")
        except Exception as e:
            logger.error(f"Failed to parse MCP historical: {e}")
            return None

    async def fetch_intraday(
        self,
        symbol: str,
        date: str,
        interval: str = "1m",
    ) -> pd.DataFrame | None:
        """Fetch intraday data for a specific date."""
        params = {
            "symbol": symbol,
            "date": date,
            "interval": interval,
        }
        data = await self._mcp_request("GET", "/v1/marketdata/intraday", params=params)
        if not data:
            return None

        try:
            df = pd.DataFrame(data.get("data", []))
            if df.empty:
                return pd.DataFrame()

            df["timestamp"] = pd.to_datetime(df["timestamp"])
            df = df.set_index("timestamp")
            return standardize(df, "nse_mcp")
        except Exception as e:
            logger.error(f"Failed to parse MCP intraday: {e}")
            return None

    async def fetch_option_chain(
        self,
        symbol: str,
        expiry: str | None = None,
    ) -> dict | None:
        """Fetch option chain via MCP."""
        params = {"symbol": symbol}
        if expiry:
            params["expiry"] = expiry
        return await self._mcp_request("GET", "/v1/marketdata/option-chain", params=params)

    async def fetch_derivatives_info(self, symbol: str) -> dict | None:
        """Fetch futures/options metadata."""
        return await self._mcp_request("GET", f"/v1/reference/derivatives/{symbol}")

    def fetch(self, start: str, end: str | None = None) -> pd.DataFrame:
        """Sync fetch for base DataSource interface."""
        return pd.DataFrame()


# ============================================
# yfinance Fallback Source
# ============================================

class NSEYFinanceSource(DataSource):
    """Fallback NSE data source using yfinance."""

    name = "nse_yfinance"

    # Proper yfinance tickers for NSE
    YFINANCE_TICKERS = {
        # Core indices (always valid)
        "nifty": "^NSEI",
        "banknifty": "^NSEBANK",
        "sensex": "^BSESN",
        # Major indices that sometimes work
        "finnifty": None,  # Known to fail
        "midcapnifty": None,  # Known to fail
        "smallcapnifty": None,  # Known to fail
        "niftyit": "^CNXIT",
        "niftypharma": "^CNXPHARMA",
        "niftyauto": "^CNXAUTO",
        "niftyfmcg": "^CNXFMCG",
        "niftymetal": "^CNXMETAL",
        "niftyrealty": "^CNXREALTY",
        "niftyenergy": "^CNXENERGY",
        "niftypsubank": "^CNXPSBANK",
        "niftyprivatebank": "^CNXPVTBANK",
        "india_vix": "^INDIAVIX",
        # Major equities (all reliably available)
        "RELIANCE": "RELIANCE.NS",
        "TCS": "TCS.NS",
        "HDFCBANK": "HDFCBANK.NS",
        "ICICIBANK": "ICICIBANK.NS",
        "HINDUNILVR": "HINDUNILVR.NS",
        "INFY": "INFY.NS",
        "ITC": "ITC.NS",
        "SBIN": "SBIN.NS",
        "BHARTIARTL": "BHARTIARTL.NS",
        "BAJFINANCE": "BAJFINANCE.NS",
        "KOTAKBANK": "KOTAKBANK.NS",
        "LT": "LT.NS",
        "AXISBANK": "AXISBANK.NS",
        "ASIANPAINT": "ASIANPAINT.NS",
        "MARUTI": "MARUTI.NS",
        "SUNPHARMA": "SUNPHARMA.NS",
        "TITAN": "TITAN.NS",
        "ULTRACEMCO": "ULTRACEMCO.NS",
        "NESTLEIND": "NESTLEIND.NS",
        "POWERGRID": "POWERGRID.NS",
        "NTPC": "NTPC.NS",
        "TECHM": "TECHM.NS",
        "WIPRO": "WIPRO.NS",
        "TATAMOTORS": "TATAMOTORS.NS",
        "BAJAJFINSV": "BAJAJFINSV.NS",
        "HCLTECH": "HCLTECH.NS",
        "ADANIENT": "ADANIENT.NS",
        "ADANIPORTS": "ADANIPORTS.NS",
        "COALINDIA": "COALINDIA.NS",
        "ONGC": "ONGC.NS",
        "TATASTEEL": "TATASTEEL.NS",
        "JSWSTEEL": "JSWSTEEL.NS",
        "GRASIM": "GRASIM.NS",
        "INDUSINDBK": "INDUSINDBK.NS",
        "CIPLA": "CIPLA.NS",
        "DRREDDY": "DRREDDY.NS",
        "EICHERMOT": "EICHERMOT.NS",
        "APOLLOHOSP": "APOLLOHOSP.NS",
        "DIVISLAB": "DIVISLAB.NS",
        "BPCL": "BPCL.NS",
        "HINDALCO": "HINDALCO.NS",
        "TATACONSUM": "TATACONSUM.NS",
        "BRITANNIA": "BRITANNIA.NS",
        "HEROMOTOCO": "HEROMOTOCO.NS",
        "UPL": "UPL.NS",
        "SBILIFE": "SBILIFE.NS",
        "HDFCLIFE": "HDFCLIFE.NS",
        # Index (works)
        "VIX": "^INDIAVIX",
    }

    # Map of which symbols are indices vs equities
    INDEX_SYMBOLS = {
        "nifty", "banknifty", "sensex", "vix",
        # Following are known to fail on yfinance, handled via NSE Public API
        "finnifty", "midcapnifty", "smallcapnifty",
        "niftyit", "niftypharma", "niftyauto", "niftyfmcg",
        "niftymetal", "niftyrealty", "niftyenergy",
        "niftypsubank", "niftyprivatebank", "india_vix",
        "nifty_metal", "nifty_pharma", "nifty_auto",
        "nifty_fmcg", "nifty_realty", "nifty_energy",
        "nifty_psu_bank", "nifty_private_bank",
    }

    def __init__(self, symbols: dict[str, str]):
        self.symbols = symbols
        # Only create yf_map for symbols that have proper yfinance tickers
        # AND that are not indices handled by the public API
        self.yf_map = {}
        for key in symbols.keys():
            # Skip known-failing indices
            if key in self.INDEX_SYMBOLS:
                continue
            ticker = self.YFINANCE_TICKERS.get(key)
            if ticker:
                self.yf_map[key] = ticker

    def fetch(self, start: str, end: str | None = None) -> pd.DataFrame:
        """Fetch all symbols. Use fetch_symbol() for a single symbol."""
        frames = {}
        for key, ticker in self.yf_map.items():
            try:
                df = yf.download(ticker, start=start, end=end, auto_adjust=False, progress=False)
                if df.empty:
                    continue
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = df.columns.get_level_values(0)
                df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
                df.columns = [f"{key}_{c}" for c in df.columns]
                frames[key] = df
            except Exception as e:
                logger.warning(f"yfinance failed for {ticker}: {e}")

        if not frames:
            return pd.DataFrame()

        return pd.concat(frames.values(), axis=1)

    def fetch_symbol(
        self,
        symbol: str,
        start: str,
        end: str | None = None,
        interval: str = "1d",
    ) -> pd.DataFrame | None:
        """Fetch a single symbol via yfinance."""
        ticker = self.YFINANCE_TICKERS.get(symbol)
        if not ticker:
            logger.debug(f"No yfinance ticker for {symbol}")
            return None

        try:
            df = yf.download(
                ticker, start=start, end=end,
                interval=interval, auto_adjust=False, progress=False
            )
            if df.empty:
                return None
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
            df.columns = [f"{symbol}_{c}" for c in df.columns]
            return standardize(df, self.name)
        except Exception as e:
            logger.warning(f"yfinance failed for {ticker}: {e}")
            return None


# ============================================
# Unified NSE Data Service
# ============================================

class NSEDataService:
    """
    Unified NSE Data Service with automatic fallback.

    Priority order:
    1. NSE MCP (if configured) - Real-time + Historical
    2. NSE Public API - Quotes, Indices, Option Chains
    3. yfinance - Fallback for indices & major stocks
    """

    # Symbols that are indices (not equity stocks)
    INDEX_SYMBOLS = {"nifty", "banknifty", "finnifty", "midcapnifty", "smallcapnifty",
                     "niftyit", "niftypharma", "niftyauto", "niftyfmcg", "niftymetal",
                     "niftyrealty", "niftyenergy", "niftypsubank", "niftyprivatebank",
                     "vix", "sensex", "nifty_metal", "nifty_pharma", "nifty_auto",
                     "nifty_fmcg", "nifty_realty", "nifty_energy", "nifty_psu_bank",
                     "nifty_private_bank", "india_vix"}

    def __init__(
        self,
        mcp_api_key: str | None = None,
        mcp_api_secret: str | None = None,
        mcp_endpoint: str | None = None,
        symbols: dict[str, str] | None = None,
    ):
        cfg = load_config()
        self.symbols = symbols or cfg.get("nse_symbols", {})

        # Initialize sources
        self.public = NSEPublicSource(self.symbols)
        self.yfinance = NSEYFinanceSource(self.symbols)
        self.mcp: NSEMCPMarketDataSource | None = None

        if mcp_api_key and mcp_api_secret and mcp_endpoint:
            self.mcp = NSEMCPMarketDataSource(
                self.symbols,
                mcp_api_key,
                mcp_api_secret,
                mcp_endpoint,
            )

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()

    async def close(self):
        await self.public.close()
        if self.mcp:
            await self.mcp.close()

    def _is_index(self, symbol: str) -> bool:
        """Check if symbol is an index."""
        return symbol.lower() in self.INDEX_SYMBOLS

    # ========================================
    # Real-time Quotes
    # ========================================

    async def get_quote(self, symbol: str) -> NSEQuote | None:
        """Get real-time quote with fallback."""
        is_index = self._is_index(symbol)

        # For indices, try indices endpoint first
        if is_index:
            quote = await self._fetch_index_quote(symbol)
            if quote:
                return quote

        # For equities, try public API
        quote = await self.public.fetch_quote(symbol)
        if quote:
            return quote

        # Fallback to yfinance (limited real-time)
        try:
            ticker = self.yfinance.yf_map.get(symbol, f"{symbol}.NS")
            yf_ticker = yf.Ticker(ticker)
            info = yf_ticker.fast_info
            return NSEQuote(
                symbol=symbol,
                last_price=info.get("last_price", 0),
                change=info.get("last_price", 0) - info.get("previous_close", 0),
                change_pct=((info.get("last_price", 0) - info.get("previous_close", 0))
                           / info.get("previous_close", 1)) * 100,
                open=info.get("open", 0),
                high=info.get("day_high", 0),
                low=info.get("day_low", 0),
                close=info.get("previous_close", 0),
                volume=info.get("volume", 0),
                value=0,
                timestamp=datetime.now(UTC),
            )
        except Exception:
            return None

    async def _fetch_index_quote(self, symbol: str) -> NSEQuote | None:
        """Fetch index quote from NSE indices endpoint."""
        # Get all indices and find the one we want
        indices = await self.public.fetch_indices()
        if not indices:
            return None

        nse_symbol = self.public.nse_symbol_map.get(symbol, symbol)
        for idx in indices:
            if idx.get("indexSymbol") == nse_symbol or idx.get("index") == nse_symbol:
                try:
                    return NSEQuote(
                        symbol=symbol,
                        last_price=float(idx.get("last", 0)),
                        change=float(idx.get("variation", 0)),
                        change_pct=float(idx.get("percentChange", 0)),
                        open=float(idx.get("open", 0)),
                        high=float(idx.get("high", 0)),
                        low=float(idx.get("low", 0)),
                        close=float(idx.get("previousClose", 0)),
                        volume=int(idx.get("totalTradedVolume", 0)) if idx.get("totalTradedVolume") else 0,
                        value=float(idx.get("totalTradedValue", 0)) if idx.get("totalTradedValue") else 0,
                        timestamp=datetime.now(UTC),
                    )
                except Exception as e:
                    logger.error(f"Failed to parse index quote for {symbol}: {e}")
                    return None
        return None

    async def get_quotes_batch(self, symbols: list[str]) -> dict[str, NSEQuote]:
        """Get multiple quotes concurrently."""
        tasks = [self.get_quote(s) for s in symbols]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        return {s: r for s, r in zip(symbols, results) if isinstance(r, NSEQuote)}

    # ========================================
    # Historical Data
    # ========================================

    async def get_historical(
        self,
        symbol: str,
        from_date: str,
        to_date: str | None = None,
        interval: str = "1d",
    ) -> pd.DataFrame | None:
        """Get historical data with fallback chain."""
        to_date = to_date or datetime.now(UTC).strftime("%Y-%m-%d")

        # Try MCP first
        if self.mcp:
            df = await self.mcp.fetch_historical(symbol, from_date, to_date, interval)
            if df is not None and not df.empty:
                return df

        # Try Public API
        df = await self.public.fetch_historical(symbol, from_date, to_date, interval)
        if df is not None and not df.empty:
            return df

        # Fallback to yfinance - fetch only the requested symbol
        return self.yfinance.fetch_symbol(symbol, from_date, to_date, interval)

    async def get_intraday(
        self,
        symbol: str,
        date: str,
        interval: str = "1m",
    ) -> pd.DataFrame | None:
        """Get intraday data for a specific date."""
        if self.mcp:
            return await self.mcp.fetch_intraday(symbol, date, interval)
        return None

    # ========================================
    # Derivatives / F&O
    # ========================================

    async def get_fno_quote(self, symbol: str, expiry: str | None = None) -> NSEQuote | None:
        """Get F&O quote."""
        if self.mcp:
            # MCP has better F&O support
            pass
        return await self.public.fetch_derivatives_quote(symbol, expiry)

    async def get_option_chain(
        self,
        symbol: str,
        expiry: str | None = None,
    ) -> dict | None:
        """Get option chain."""
        if self.mcp:
            return await self.mcp.fetch_option_chain(symbol, expiry)
        return await self.public.fetch_option_chain(symbol, expiry)

    # ========================================
    # Indices & Market Info
    # ========================================

    async def get_indices(self) -> list[dict]:
        """Get all NSE indices."""
        return await self.public.fetch_indices()

    async def get_market_status(self) -> dict | None:
        """Get market status."""
        return await self.public.fetch_market_status()

    # ========================================
    # Symbol Search
    # ========================================

    def search_symbols(self, query: str) -> list[NSESymbol]:
        """Search symbols by name or symbol."""
        results = []
        query_lower = query.lower()
        for key, nse_symbol in self.symbols.items():
            if query_lower in key.lower() or query_lower in nse_symbol.lower():
                results.append(NSESymbol(
                    symbol=key,
                    name=nse_symbol,
                    segment=NSESegment.EQUITY,
                ))
        return results

    # ========================================
    # Cleanup
    # ========================================

    async def close(self):
        await self.public.close()
        if self.mcp:
            await self.mcp.close()


# ============================================
# Convenience Functions
# ============================================

async def create_nse_service(
    mcp_api_key: str | None = None,
    mcp_api_secret: str | None = None,
    mcp_endpoint: str | None = None,
) -> NSEDataService:
    """Create and initialize NSE Data Service."""
    cfg = load_config()
    mcp_key = mcp_api_key or cfg.get("nse_mcp_api_key")
    mcp_secret = mcp_api_secret or cfg.get("nse_mcp_api_secret")
    mcp_ep = mcp_endpoint or cfg.get("nse_mcp_endpoint")

    service = NSEDataService(
        mcp_api_key=mcp_key,
        mcp_api_secret=mcp_secret,
        mcp_endpoint=mcp_ep,
    )
    return service


# ============================================
# MCP WebSocket Handler (for real-time streaming)
# ============================================

class NSEMCPWebSocket:
    """
    WebSocket client for NSE MCP real-time market data.

    Usage:
        ws = NSEMCPWebSocket(mcp_endpoint, api_key, api_secret)
        await ws.connect()
        await ws.subscribe(["RELIANCE", "TCS", "NIFTY"])
        async for tick in ws.listen():
            process(tick)
    """

    def __init__(
        self,
        mcp_endpoint: str,
        api_key: str,
        api_secret: str,
    ):
        self.mcp_endpoint = mcp_endpoint.replace("https://", "wss://").replace("http://", "ws://")
        self.api_key = api_key
        self.api_secret = api_secret
        self.ws: aiohttp.ClientWebSocketResponse | None = None
        self.subscriptions: dict[str, str] = {}  # subscription_id -> symbols

    async def connect(self):
        """Connect to MCP WebSocket."""
        import base64

        auth_header = base64.b64encode(f"{self.api_key}:{self.api_secret}".encode()).decode()
        headers = {"Authorization": f"Basic {auth_header}"}

        session = aiohttp.ClientSession()
        self.ws = await session.ws_connect(
            f"{self.mcp_endpoint}/v1/marketdata/stream",
            headers={"Authorization": f"Bearer {await self._get_token()}"},
            heartbeat=30,
        )

    async def _get_token(self) -> str:
        """Get MCP access token."""
        # Implement token fetch
        return "token"

    async def subscribe(self, symbols: list[str], exchange: str = "NSE", segment: str = "EQUITY"):
        """Subscribe to symbols."""
        if not self.ws:
            raise RuntimeError("Not connected")

        msg = {
            "action": "subscribe",
            "symbols": symbols,
            "exchange": exchange,
            "segment": segment,
            "fields": ["ltp", "ltq", "bid", "ask", "volume", "oi", "high", "low", "open"],
        }
        await self.ws.send_json(msg)

    async def unsubscribe(self, symbols: list[str]):
        """Unsubscribe from symbols."""
        if not self.ws:
            return
        msg = {"action": "unsubscribe", "symbols": symbols}
        await self.ws.send_json(msg)

    async def listen(self):
        """Listen for market data ticks."""
        if not self.ws:
            return

        async for msg in self.ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                data = msg.json()
                yield data
            elif msg.type == aiohttp.WSMsgType.ERROR:
                break

    async def close(self):
        if self.ws:
            await self.ws.close()