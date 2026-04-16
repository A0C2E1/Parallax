"""Tests for the ACLED armed conflict data source module."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.sources.acled import ACLEDSource


@pytest.fixture
def acled() -> ACLEDSource:
    return ACLEDSource(config={"api_key": "test_key", "email": "test@test.com"})


@pytest.fixture
def acled_record() -> dict:
    """Realistic ACLED API record."""
    return {
        "data_id": "12345",
        "event_date": "2024-02-15",
        "event_type": "Explosions/Remote violence",
        "sub_event_type": "Shelling/artillery/missile attack",
        "actor1": "Military Forces of Russia",
        "actor2": "Military Forces of Ukraine",
        "country": "Ukraine",
        "admin1": "Kharkiv",
        "location": "Kharkiv",
        "latitude": "49.9935",
        "longitude": "36.2304",
        "fatalities": "0",
        "notes": "Russian forces launched a cruise missile at Kharkiv energy infrastructure",
        "source": "Ukrainian General Staff",
        "source_scale": "Other",
        "geo_precision": "1",
        "interaction": "12",
    }


class TestParseRecord:
    def test_valid_record(self, acled: ACLEDSource, acled_record: dict):
        obs = acled._parse_record(acled_record)
        assert obs is not None
        assert obs.source_type.value == "api_acled"
        assert obs.source_name == "acled_conflict"
        assert obs.lat == pytest.approx(49.9935)
        assert obs.lon == pytest.approx(36.2304)
        assert obs.timestamp_start == datetime(2024, 2, 15, tzinfo=timezone.utc)
        assert obs.signal_summary["event_type"] == "Explosions/Remote violence"
        assert obs.signal_summary["fatalities"] == 0
        assert obs.signal_summary["country"] == "Ukraine"
        assert obs.metadata["acled_data_id"] == "12345"
        assert 0.0 <= obs.confidence_raw <= 1.0

    def test_missing_coords(self, acled: ACLEDSource, acled_record: dict):
        acled_record["latitude"] = "0"
        acled_record["longitude"] = "0"
        assert acled._parse_record(acled_record) is None

    def test_bad_date(self, acled: ACLEDSource, acled_record: dict):
        acled_record["event_date"] = "not-a-date"
        assert acled._parse_record(acled_record) is None

    def test_missing_date(self, acled: ACLEDSource, acled_record: dict):
        acled_record["event_date"] = ""
        assert acled._parse_record(acled_record) is None


class TestConfidence:
    @pytest.mark.parametrize(
        "precision,expected_min",
        [(1, 0.80), (2, 0.60), (3, 0.35)],
    )
    def test_geo_precision(self, precision: int, expected_min: float):
        conf = ACLEDSource._compute_confidence("Other", precision)
        assert conf >= expected_min
        assert conf <= 1.0

    def test_international_boost(self):
        base = ACLEDSource._compute_confidence("", 1)
        boosted = ACLEDSource._compute_confidence("International", 1)
        assert boosted >= base


class TestDateFilter:
    def test_format(self, acled: ACLEDSource):
        result = acled._build_date_filter()
        parts = result.split("|")
        assert len(parts) == 2
        # Both should be valid ISO dates
        datetime.strptime(parts[0], "%Y-%m-%d")
        datetime.strptime(parts[1], "%Y-%m-%d")

    def test_uses_last_fetch(self, acled: ACLEDSource):
        acled._last_fetch = datetime(2024, 6, 1, tzinfo=timezone.utc)
        result = acled._build_date_filter()
        assert result.startswith("2024-06-01|")


class TestNoCredentials:
    @pytest.mark.asyncio
    async def test_fetch_returns_empty(self):
        source = ACLEDSource()  # no config → no credentials
        result = await source.fetch()
        assert result == []

    @pytest.mark.asyncio
    async def test_health_check_fails(self):
        source = ACLEDSource()
        assert await source.health_check() is False
