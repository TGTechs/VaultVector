from datetime import datetime

import pytest


def _has_planetary_backend() -> bool:
    """Check if any planetary backend is available."""
    try:
        from vaultvector.planetary.engine import get_engine
        get_engine()
        return True
    except ImportError:
        return False


def _get_backend_name() -> str:
    """Get the name of the active backend."""
    try:
        from vaultvector.planetary.engine import get_engine
        engine = get_engine()
        return type(engine).__name__
    except ImportError:
        return "none"


@pytest.mark.skipif(not _has_planetary_backend(), reason="no planetary backend installed")
def test_sun_at_march_equinox_tropical():
    from vaultvector.planetary.ephemeris import angular_separation, positions
    pos = positions(datetime(2024, 3, 20, 12), sidereal=False)
    # Sun should be near 0 degrees (vernal equinox) in tropical zodiac
    assert angular_separation(pos["sun"]["lon"], 0.0) < 1.0


@pytest.mark.skipif(not _has_planetary_backend(), reason="no planetary backend installed")
def test_sidereal_differs_from_tropical_by_ayanamsa():
    from vaultvector.planetary.ephemeris import positions
    t = positions(datetime(2024, 3, 20, 12), sidereal=False)["sun"]["lon"]
    s = positions(datetime(2024, 3, 20, 12), sidereal=True)["sun"]["lon"]
    # Lahiri ayanamsa is approximately 24 degrees in 2024
    assert 22 < (t - s) % 360 < 26


@pytest.mark.skipif(not _has_planetary_backend(), reason="no planetary backend installed")
def test_ketu_opposite_rahu():
    from vaultvector.planetary.ephemeris import angular_separation, positions
    pos = positions(datetime(2024, 1, 1))
    # Ketu should be opposite Rahu (180 degrees apart)
    assert abs(angular_separation(pos["rahu"]["lon"], pos["ketu"]["lon"]) - 180) < 1e-6


@pytest.mark.skipif(not _has_planetary_backend(), reason="no planetary backend installed")
def test_daily_features_shape():
    from vaultvector.planetary.ephemeris import daily_features
    df = daily_features("2024-01-01", "2024-01-10")
    assert len(df) == 10 and "pln_lunar_phase" in df.columns


@pytest.mark.skipif(not _has_planetary_backend(), reason="no planetary backend installed")
def test_all_bodies_present():
    """Test that all expected bodies are returned."""
    from vaultvector.planetary.ephemeris import positions
    pos = positions(datetime(2024, 1, 1))
    expected_bodies = ["sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn", "rahu", "ketu"]
    for body in expected_bodies:
        assert body in pos
        assert "lon" in pos[body]
        assert "speed" in pos[body]
        assert "retro" in pos[body]


@pytest.mark.skipif(not _has_planetary_backend(), reason="no planetary backend installed")
def test_engine_switching():
    """Test that we can switch between engines."""
    from vaultvector.planetary.engine import get_engine, set_engine

    # Test auto mode
    set_engine("auto")
    engine = get_engine()
    assert engine.is_available()

    # Test explicit skyfield
    set_engine("skyfield")
    engine = get_engine()
    assert engine.is_available()
    assert type(engine).__name__ == "SkyfieldEngine"

    # Test swiss (should fail if not installed)
    try:
        set_engine("swiss")
        engine = get_engine()
        assert type(engine).__name__ == "SwissEphemerisEngine"
    except ImportError:
        # Expected if pyswisseph not installed
        pass

    # Reset to auto
    set_engine("auto")