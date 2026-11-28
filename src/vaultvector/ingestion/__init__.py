"""VaultVector Ingestion Package.

Market data ingestion from multiple sources:
- Yahoo Finance (US/Global)
- NSE (India) via MCP, Public API, yfinance fallback
- FRED (Macro)
- Custom sources
"""

from vaultvector.ingestion.base import DataSource, standardize
from vaultvector.ingestion.prices import (
    YahooSource,
    fetch_metals,
    fetch_market_context,
    save_raw,
)
from vaultvector.ingestion.macro import fetch_macro
from vaultvector.ingestion.nse import (
    NSEDataService,
    NSEPublicSource,
    NSEMCPMarketDataSource,
    NSEYFinanceSource,
    NSESymbol,
    NSEQuote,
    NSESegment,
    NSEInterval,
    create_nse_service,
)

__all__ = [
    "DataSource",
    "standardize",
    "YahooSource",
    "fetch_metals",
    "fetch_market_context",
    "save_raw",
    "fetch_macro",
    "NSEDataService",
    "NSEPublicSource",
    "NSEMCPMarketDataSource",
    "NSEYFinanceSource",
    "NSESymbol",
    "NSEQuote",
    "NSESegment",
    "NSEInterval",
    "create_nse_service",
]