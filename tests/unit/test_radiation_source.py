"""Tests for the radiation monitoring source module."""

from __future__ import annotations

import pytest

from services.sources.radiation import RadiationSource


@pytest.fixture
def source() -> RadiationSource:
    return RadiationSource()


class TestParseMeasurement:
    def test_valid(self, source: RadiationSource):
        m = {
            "latitude": 50.45,
            "longitude": 30.52,
            "value": 30,
            "unit": "cpm",
            "captured_at": "2024-06-15T12:00:00Z",
            "device_id": "dev-001",
            "id": 12345,
        }
        obs = source._parse_measurement(m)
        assert obs is not None
        assert obs.lat == pytest.approx(50.45)
        assert obs.signal_summary["usv_per_hour"] == pytest.approx(0.25, abs=0.01)

    def test_no_coords(self, source: RadiationSource):
        m = {"value": 30, "unit": "cpm"}
        assert source._parse_measurement(m) is None


class TestCPMConversion:
    def test_120_cpm_is_1_usv(self, source: RadiationSource):
        m = {"latitude": 50, "longitude": 30, "value": 120, "unit": "cpm"}
        obs = source._parse_measurement(m)
        assert obs.signal_summary["usv_per_hour"] == pytest.approx(1.0, abs=0.01)

    def test_usv_unit_no_conversion(self, source: RadiationSource):
        m = {"latitude": 50, "longitude": 30, "value": 0.15, "unit": "usv"}
        obs = source._parse_measurement(m)
        assert obs.signal_summary["usv_per_hour"] == pytest.approx(0.15)


class TestElevatedConfidence:
    def test_elevated(self, source: RadiationSource):
        m = {"latitude": 50, "longitude": 30, "value": 60, "unit": "cpm"}
        obs = source._parse_measurement(m)
        # 60/120 = 0.5 µSv/h → elevated (>0.3)
        assert obs.confidence_raw == 0.7

    def test_normal(self, source: RadiationSource):
        m = {"latitude": 50, "longitude": 30, "value": 12, "unit": "cpm"}
        obs = source._parse_measurement(m)
        # 12/120 = 0.1 µSv/h → normal
        assert obs.confidence_raw == 0.4
