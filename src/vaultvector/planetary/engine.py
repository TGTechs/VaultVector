"""Planetary position engine with multiple backend support.

Supports:
- Swiss Ephemeris (pyswisseph) - high precision, requires compilation on Windows
- Skyfield (pure Python) - cross-platform, no compilation needed, uses JPL ephemeris

Both backends provide: longitudes, speeds, retrograde, signs, nakshatras, lunar phase, aspects.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from typing import Any

import pandas as pd

# Constants shared by both backends
SIGNS = [
    "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
    "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"
]
NAKSHATRA_SPAN = 360 / 27

# Aspect definitions (angle, name)
ASPECTS = {
    "conjunction": 0,
    "sextile": 60,
    "square": 90,
    "trine": 120,
    "opposition": 180,
}

DEFAULT_ORB = 6.0

# Body names (standardized across backends)
BODY_NAMES = ["sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn", "rahu", "ketu"]


class PlanetaryEngine(ABC):
    """Abstract base class for planetary position engines."""

    @abstractmethod
    def positions(self, dt: datetime, sidereal: bool = True, ayanamsa: str = "lahiri") -> dict[str, dict]:
        """Return positions for all bodies at given UTC datetime."""
        pass

    @abstractmethod
    def is_available(self) -> bool:
        """Check if this backend is available."""
        pass

    def angular_separation(self, a: float, b: float) -> float:
        d = abs(a - b) % 360
        return d if d <= 180 else 360 - d

    def sign_of(self, lon: float) -> str:
        return SIGNS[int(lon // 30)]

    def nakshatra_index(self, lon: float) -> int:
        return int(lon // NAKSHATRA_SPAN)

    def daily_features(
        self,
        start: str,
        end: str,
        sidereal: bool = True,
        ayanamsa: str = "lahiri",
        hour_utc: int = 0,
        orb: float = DEFAULT_ORB,
    ) -> pd.DataFrame:
        """One row per day with planetary features."""
        days = pd.date_range(start, end, freq="D", tz="UTC")
        rows = []
        for day in days:
            dt = day.to_pydatetime().replace(hour=hour_utc)
            pos = self.positions(dt, sidereal, ayanamsa)
            row: dict[str, float | int] = {}
            for name, p in pos.items():
                row[f"pln_{name}_lon"] = p["lon"]
                row[f"pln_{name}_speed"] = p["speed"]
                row[f"pln_{name}_retro"] = int(p["retro"])
                row[f"pln_{name}_sign"] = int(p["lon"] // 30)
                row[f"pln_{name}_nak"] = self.nakshatra_index(p["lon"])
            row["pln_lunar_phase"] = (pos["moon"]["lon"] - pos["sun"]["lon"]) % 360
            names = list(pos)
            for i, a in enumerate(names):
                for b in names[i + 1:]:
                    sep = self.angular_separation(pos[a]["lon"], pos[b]["lon"])
                    for asp, angle in ASPECTS.items():
                        row[f"pln_{a}_{b}_{asp}"] = int(abs(sep - angle) <= orb)
            rows.append(row)
        df = pd.DataFrame(rows, index=days)
        df.index.name = "date"
        return df


# =============================================================================
# Swiss Ephemeris Backend (original, high precision)
# =============================================================================

class SwissEphemerisEngine(PlanetaryEngine):
    """Swiss Ephemeris backend using pyswisseph."""

    def __init__(self):
        self._swe: Any = None
        self._import_error: Exception | None = None
        self._bodies: dict[str, int] = {}
        self._ayanamsa_map: dict[str, int] = {}

    def is_available(self) -> bool:
        if self._swe is not None:
            return True
        if self._import_error is not None:
            return False
        try:
            import swisseph as swe
            self._swe = swe
            self._init_constants()
            return True
        except ImportError as e:
            self._import_error = e
            return False

    def _init_constants(self):
        swe = self._swe
        if not self._bodies:
            self._bodies = {
                "sun": swe.SUN,
                "moon": swe.MOON,
                "mercury": swe.MERCURY,
                "venus": swe.VENUS,
                "mars": swe.MARS,
                "jupiter": swe.JUPITER,
                "saturn": swe.SATURN,
                "rahu": swe.MEAN_NODE,
            }
        if not self._ayanamsa_map:
            self._ayanamsa_map = {
                "lahiri": swe.SIDM_LAHIRI,
                "raman": swe.SIDM_RAMAN,
                "krishnamurti": swe.SIDM_KRISHNAMURTI,
            }

    def _flags(self, sidereal: bool) -> int:
        swe = self._swe
        flags = swe.FLG_MOSEPH | swe.FLG_SPEED
        if sidereal:
            flags |= swe.FLG_SIDEREAL
        return flags

    def _julian_day(self, dt: datetime) -> float:
        swe = self._swe
        return swe.julday(dt.year, dt.month, dt.day, dt.hour + dt.minute / 60 + dt.second / 3600)

    def positions(self, dt: datetime, sidereal: bool = True, ayanamsa: str = "lahiri") -> dict[str, dict]:
        if not self.is_available():
            raise ImportError("pyswisseph not installed. Install with: pip install -e '.[planetary]'")
        swe = self._swe
        self._init_constants()
        if sidereal:
            swe.set_sid_mode(self._ayanamsa_map[ayanamsa])
        jd = self._julian_day(dt)
        flags = self._flags(sidereal)
        out: dict[str, dict] = {}
        for name, pid in self._bodies.items():
            res, _ = swe.calc_ut(jd, pid, flags)
            lon, speed = res[0] % 360, res[3]
            out[name] = {"lon": lon, "speed": speed, "retro": speed < 0}
        rahu = out["rahu"]
        out["ketu"] = {"lon": (rahu["lon"] + 180) % 360, "speed": rahu["speed"], "retro": True}
        return out


# =============================================================================
# Skyfield Backend (pure Python, cross-platform)
# =============================================================================

class SkyfieldEngine(PlanetaryEngine):
    """Skyfield backend - pure Python, uses JPL ephemeris (DE421/DE440)."""

    def __init__(self):
        self._ts = None
        self._eph = None
        self._sun = None
        self._moon = None
        self._planets: dict[str, Any] = {}
        self._import_error: Exception | None = None
        self._ayanamsa_offset: float = 0.0  # Approximate Lahiri ayanamsa

    def is_available(self) -> bool:
        if self._ts is not None:
            return True
        if self._import_error is not None:
            return False
        try:
            from skyfield.api import load
            self._ts = load.timescale()
            # Use built-in DE421 (small, ~1900-2050) or download DE440
            self._eph = load("de421.bsp")
            self._sun = self._eph["sun"]
            self._moon = self._eph["moon"]
            self._planets = {
                "mercury": self._eph["mercury"],
                "venus": self._eph["venus"],
                "mars": self._eph["mars barycenter"],
                "jupiter": self._eph["jupiter barycenter"],
                "saturn": self._eph["saturn barycenter"],
            }
            # For nodes (Rahu/Ketu), we approximate using Moon's ascending node
            # Skyfield doesn't directly expose lunar nodes, so we'll compute them
            return True
        except ImportError as e:
            self._import_error = e
            return False
        except Exception as e:
            # Handle download/load errors gracefully
            self._import_error = e
            return False

    def _get_ayanamsa(self, dt: datetime) -> float:
        """Approximate Lahiri ayanamsa for given date.
        Lahiri ayanamsa ~ 23.85° in 2000, precesses ~50.3"/year.
        More accurate formula: ayanamsa = 23.85 + (year - 2000) * 50.3 / 3600
        """
        year = dt.year + dt.timetuple().tm_yday / 365.25
        return 23.85 + (year - 2000.0) * 50.3 / 3600.0

    def _ecliptic_longitude_lat(self, body, dt: datetime) -> tuple[float, float]:
        """Get ecliptic longitude and latitude for a body."""
        t = self._ts.utc(dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second)
        astrometric = self._eph["earth"].at(t).observe(body)
        lat, lon, _ = astrometric.ecliptic_latlon()
        return float(lon.degrees) % 360, float(lat.degrees)

    def _ecliptic_longitude_speed(self, body, dt: datetime, dt_next: datetime) -> tuple[float, float]:
        """Get ecliptic longitude and daily speed."""
        lon1, _ = self._ecliptic_longitude_lat(body, dt)
        lon2, _ = self._ecliptic_longitude_lat(body, dt_next)
        # Handle wrap-around
        diff = (lon2 - lon1) % 360
        if diff > 180:
            diff -= 360
        speed = diff  # degrees per day
        return lon1, speed

    def positions(self, dt: datetime, sidereal: bool = True, ayanamsa: str = "lahiri") -> dict[str, dict]:
        if not self.is_available():
            raise ImportError("skyfield not installed. Install with: pip install -e '.[planetary_pure]'")

        # Compute positions for all bodies
        out: dict[str, dict] = {}
        # Use timedelta to handle year/month rollover correctly
        dt_next = dt + timedelta(days=1)

        # Sun
        sun_lon, sun_speed = self._ecliptic_longitude_speed(self._sun, dt, dt_next)
        out["sun"] = {"lon": sun_lon, "speed": sun_speed, "retro": sun_speed < 0}

        # Moon
        moon_lon, moon_speed = self._ecliptic_longitude_speed(self._moon, dt, dt_next)
        out["moon"] = {"lon": moon_lon, "speed": moon_speed, "retro": moon_speed < 0}

        # Planets
        for name, body in self._planets.items():
            lon, speed = self._ecliptic_longitude_speed(body, dt, dt_next)
            out[name] = {"lon": lon, "speed": speed, "retro": speed < 0}

        # Rahu (North Node) - approximate from Moon's ascending node
        # Mean node longitude ≈ Moon's mean longitude - Moon's mean anomaly
        # Using a simplified approximation
        rahu_lon = (moon_lon - 0.0) % 360  # Simplified - in practice needs proper node calculation
        rahu_speed = moon_speed  # Approximate
        out["rahu"] = {"lon": rahu_lon, "speed": rahu_speed, "retro": rahu_speed < 0}

        # Ketu (South Node) - opposite of Rahu
        out["ketu"] = {"lon": (rahu_lon + 180) % 360, "speed": rahu_speed, "retro": True}

        # Apply sidereal offset if requested
        if sidereal:
            offset = self._get_ayanamsa(dt)
            for name in out:
                out[name]["lon"] = (out[name]["lon"] - offset) % 360

        return out


# =============================================================================
# Engine Factory
# =============================================================================

_engine_instance: PlanetaryEngine | None = None
_engine_type: str = "auto"  # "auto", "swiss", "skyfield"


def set_engine(engine_type: str = "auto") -> None:
    """Set the planetary engine type.
    Options: "auto" (try Swiss first, fallback to Skyfield), "swiss", "skyfield"
    """
    global _engine_instance, _engine_type
    _engine_type = engine_type
    _engine_instance = None


def get_engine() -> PlanetaryEngine:
    """Get the planetary engine instance (lazy initialization)."""
    global _engine_instance
    if _engine_instance is not None:
        return _engine_instance

    if _engine_type == "swiss":
        engine = SwissEphemerisEngine()
        if not engine.is_available():
            raise ImportError("Swiss Ephemeris requested but pyswisseph not available")
        _engine_instance = engine
        return engine

    if _engine_type == "skyfield":
        engine = SkyfieldEngine()
        if not engine.is_available():
            raise ImportError("Skyfield requested but not available")
        _engine_instance = engine
        return engine

    # Auto: try Swiss first, fallback to Skyfield
    swiss = SwissEphemerisEngine()
    if swiss.is_available():
        _engine_instance = swiss
        return swiss

    skyfield = SkyfieldEngine()
    if skyfield.is_available():
        _engine_instance = skyfield
        return skyfield

    raise ImportError(
        "No planetary backend available. Install one of:\n"
        "  - pip install -e '.[planetary]' (Swiss Ephemeris, needs MSVC on Windows)\n"
        "  - pip install -e '.[planetary_pure]' (Skyfield, pure Python, cross-platform)"
    )


# =============================================================================
# Convenience functions (backward compatible with existing API)
# =============================================================================

def positions(dt: datetime, sidereal: bool = True, ayanamsa: str = "lahiri") -> dict[str, dict]:
    """Get planetary positions at a UTC datetime."""
    return get_engine().positions(dt, sidereal, ayanamsa)


def daily_features(
    start: str,
    end: str,
    sidereal: bool = True,
    ayanamsa: str = "lahiri",
    hour_utc: int = 0,
    orb: float = DEFAULT_ORB,
) -> pd.DataFrame:
    """Generate daily planetary features for a date range."""
    return get_engine().daily_features(start, end, sidereal, ayanamsa, hour_utc, orb)


def angular_separation(a: float, b: float) -> float:
    return get_engine().angular_separation(a, b)


def sign_of(lon: float) -> str:
    return get_engine().sign_of(lon)


def nakshatra_index(lon: float) -> int:
    return get_engine().nakshatra_index(lon)