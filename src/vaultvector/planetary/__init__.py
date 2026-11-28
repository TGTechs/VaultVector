"""Planetary features module.

Provides multiple backend options:
- Swiss Ephemeris (pyswisseph): High precision, AGPL licensed, requires compilation on Windows
- Skyfield (pure Python): Cross-platform, no compilation, uses JPL ephemeris

Usage:
    from vaultvector.planetary import positions, daily_features

    # Or explicitly choose backend:
    from vaultvector.planetary.engine import set_engine
    set_engine("skyfield")  # or "swiss", "auto" (default)
"""
from vaultvector.planetary.engine import (  # noqa: F401
    positions,
    daily_features,
    angular_separation,
    sign_of,
    nakshatra_index,
    get_engine,
    set_engine,
    PlanetaryEngine,
    SwissEphemerisEngine,
    SkyfieldEngine,
    BODY_NAMES,
    ASPECTS,
    DEFAULT_ORB,
    SIGNS,
    NAKSHATRA_SPAN,
)
from vaultvector.planetary.ephemeris import (  # noqa: F401
    BODIES,
    AYANAMSA,
)

__all__ = [
    "positions",
    "daily_features",
    "angular_separation",
    "sign_of",
    "nakshatra_index",
    "get_engine",
    "set_engine",
    "PlanetaryEngine",
    "SwissEphemerisEngine",
    "SkyfieldEngine",
    "BODY_NAMES",
    "ASPECTS",
    "DEFAULT_ORB",
    "SIGNS",
    "NAKSHATRA_SPAN",
    "BODIES",
    "AYANAMSA",
]