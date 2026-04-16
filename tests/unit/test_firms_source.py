"""Tests for the NASA FIRMS satellite thermal anomaly source module."""

from __future__ import annotations

import pytest

from services.sources.firms import FIRMSSource, _safe_float, _safe_int


@pytest.fixture
def firms() -> FIRMSSource:
    return FIRMSSource(config={"map_key": "test_key"})


@pytest.fixture
def firms_row() -> dict:
    """Realistic FIRMS CSV row (VIIRS)."""
    return {
        "latitude": "49.9935",
        "longitude": "36.2304",
        "bright_ti4": "345.2",
        "scan": "0.39",
        "track": "0.36",
        "acq_date": "2024-02-15",
        "acq_time": "0830",
        "satellite": "N",
        "instrument": "VIIRS",
        "confidence": "nominal",
        "version": "2.0NRT",
        "bright_ti5": "298.1",
        "frp": "25.4",
        "daynight": "N",
        "type": "0",
    }


class TestParseRow:
    def test_valid_row(self, firms: FIRMSSource, firms_row: dict):
        obs = firms._parse_row(firms_row)
        assert obs is not None
        assert obs.source_type.value == "api_firms"
        assert obs.source_name == "nasa_firms_thermal"
        assert obs.lat == pytest.approx(49.9935)
        assert obs.lon == pytest.approx(36.2304)
        assert obs.signal_summary["brightness_ti4_K"] == pytest.approx(345.2)
        assert obs.signal_summary["fire_radiative_power_MW"] == pytest.approx(25.4)
        assert obs.signal_summary["confidence"] == "nominal"
        assert obs.signal_summary["daynight"] == "N"

    def test_zero_coords_rejected(self, firms: FIRMSSource, firms_row: dict):
        firms_row["latitude"] = "0"
        firms_row["longitude"] = "0"
        assert firms._parse_row(firms_row) is None

    def test_low_confidence_filtered(self, firms_row: dict):
        """With min_confidence='nominal', low-confidence detections are dropped."""
        source = FIRMSSource(config={"map_key": "k", "min_confidence": "nominal"})
        firms_row["confidence"] = "low"
        assert source._parse_row(firms_row) is None

    def test_low_confidence_passes_when_allowed(self, firms_row: dict):
        source = FIRMSSource(config={"map_key": "k", "min_confidence": "low"})
        firms_row["confidence"] = "low"
        assert source._parse_row(firms_row) is not None

    def test_high_confidence_filter(self, firms_row: dict):
        source = FIRMSSource(config={"map_key": "k", "min_confidence": "high"})
        firms_row["confidence"] = "nominal"
        assert source._parse_row(firms_row) is None
        firms_row["confidence"] = "high"
        assert source._parse_row(firms_row) is not None


class TestConfidence:
    @pytest.mark.parametrize(
        "conf_str,frp,expected_min,expected_max",
        [
            ("high", None, 0.85, 0.85),
            ("nominal", None, 0.60, 0.60),
            ("low", None, 0.30, 0.30),
            ("high", 150.0, 0.90, 1.0),  # FRP > 100 → +0.10 boost
            ("nominal", 75.0, 0.60, 0.70),  # FRP > 50 → +0.05 boost
        ],
    )
    def test_confidence_values(
        self, conf_str: str, frp: float | None, expected_min: float, expected_max: float
    ):
        result = FIRMSSource._compute_confidence(conf_str, frp)
        assert result >= expected_min
        assert result <= expected_max


class TestNoKey:
    @pytest.mark.asyncio
    async def test_fetch_returns_empty(self):
        source = FIRMSSource()  # no config
        assert await source.fetch() == []

    @pytest.mark.asyncio
    async def test_health_check_fails(self):
        source = FIRMSSource()
        assert await source.health_check() is False


class TestSafeFloat:
    @pytest.mark.parametrize(
        "val,expected",
        [
            ("3.14", 3.14),
            ("0", 0.0),
            (None, None),
            ("", None),
            ("abc", None),
        ],
    )
    def test_cases(self, val, expected):
        result = _safe_float(val)
        if expected is None:
            assert result is None
        else:
            assert result == pytest.approx(expected)


class TestSafeInt:
    @pytest.mark.parametrize(
        "val,expected",
        [("42", 42), ("0", 0), (None, None), ("", None), ("x", None)],
    )
    def test_cases(self, val, expected):
        result = _safe_int(val)
        if expected is None:
            assert result is None
        else:
            assert result == expected
