"""Planetary position engine built on the Swiss Ephemeris.

Uses the built-in Moshier ephemeris by default so it works without data files.
Supports tropical or sidereal (Lahiri etc.) zodiacs.
NOTE: pyswisseph is AGPL - a commercial licence is needed for closed-source/commercial use.

This module is kept for backward compatibility. New code should use
`vaultvector.planetary.engine` which supports multiple backends including
pure-Python Skyfield (cross-platform, no compilation needed).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

# Re-export from engine module for backward compatibility
from vaultvector.planetary.engine import (  # noqa: F401
    angular_separation,
    daily_features,
    nakshatra_index,
    positions,
    sign_of,
    BODY_NAMES,
    ASPECTS,
    DEFAULT_ORB,
    SIGNS,
    NAKSHATRA_SPAN,
    PlanetaryEngine,
    SwissEphemerisEngine,
    SkyfieldEngine,
    get_engine,
    set_engine,
)

# Lazy import for original swisseph constants (for code that accesses them directly)
_swe: Any = None
_swe_import_error: Exception | None = None
BODIES: dict[str, int] = {}
AYANAMSA: dict[str, int] = {}


def _get_swe():
    """Lazily import swisseph, raising a clear error if not available."""
    global _swe, _swe_import_error, BODIES, AYANAMSA
    if _swe is not None:
        return _swe
    if _swe_import_error is not None:
        raise _swe_import_error
    try:
        import swisseph as swe
        _swe = swe
        if not BODIES:
            BODIES = {
                "sun": swe.SUN,
                "moon": swe.MOON,
                "mercury": swe.MERCURY,
                "venus": swe.VENUS,
                "mars": swe.MARS,
                "jupiter": swe.JUPITER,
                "saturn": swe.SATURN,
                "rahu": swe.MEAN_NODE,
            }
        if not AYANAMSA:
            AYANAMSA = {"lahiri": swe.SIDM_LAHIRI, "raman": swe.SIDM_RAMAN, "krishnamurti": swe.SIDM_KRISHNAMURTI}
        return _swe
    except ImportError:
        _swe_import_error = ImportError(
            "Planetary features require 'pyswisseph' package. "
            "Install with: pip install -e '.[planetary]' "
            "(requires Microsoft Visual C++ Build Tools on Windows)\n"
            "Or use pure-Python backend: pip install -e '.[planetary_pure]'"
        )
        raise _swe_import_error


# For backward compatibility - these functions now delegate to the engine
# but keep the original signatures for any code that calls them directly

# Note: The main functions (positions, daily_features, etc.) are now imported
# from engine.py above. This file maintains backward compatibility for any
# code that imports from vaultvector.planetary.ephemeris directly.