"""Tests for the GDELT global event data source module."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services.sources.gdelt import GDELTSource


@pytest.fixture
def gdelt() -> GDELTSource:
    return GDELTSource()


@pytest.fixture
def geojson_feature() -> dict:
    """Realistic GDELT GeoJSON feature."""
    return {
        "type": "Feature",
        "geometry": {
            "type": "Point",
            "coordinates": [36.2304, 49.9935],
        },
        "properties": {
            "name": "Russian missile strike hits Kharkiv energy grid",
            "url": "https://reuters.com/article/12345",
            "urlpubtimedate": "20240215T083000Z",
            "domain": "reuters.com",
            "sourceurl": "https://reuters.com/article/12345",
            "urltone": "-5.2,1.3,6.5,7.8,12.1,3.2,450",
        },
    }


class TestParseFeature:
    def test_valid_feature(self, gdelt: GDELTSource, geojson_feature: dict):
        obs = gdelt._parse_feature(geojson_feature)
        assert obs is not None
        assert obs.source_type.value == "api_gdelt"
        assert obs.source_name == "gdelt_events"
        assert obs.lat == pytest.approx(49.9935)
        assert obs.lon == pytest.approx(36.2304)
        assert obs.signal_summary["domain"] == "reuters.com"
        assert obs.signal_summary["name"].startswith("Russian")
        assert "tone" in obs.signal_summary

    def test_no_geometry(self, gdelt: GDELTSource, geojson_feature: dict):
        geojson_feature["geometry"] = None
        assert gdelt._parse_feature(geojson_feature) is None

    def test_non_point_geometry(self, gdelt: GDELTSource, geojson_feature: dict):
        geojson_feature["geometry"]["type"] = "Polygon"
        assert gdelt._parse_feature(geojson_feature) is None

    def test_empty_coordinates(self, gdelt: GDELTSource, geojson_feature: dict):
        geojson_feature["geometry"]["coordinates"] = []
        assert gdelt._parse_feature(geojson_feature) is None

    def test_null_island_rejected(self, gdelt: GDELTSource, geojson_feature: dict):
        geojson_feature["geometry"]["coordinates"] = [0.0, 0.0]
        assert gdelt._parse_feature(geojson_feature) is None


class TestConfidence:
    @pytest.mark.parametrize(
        "domain,expected",
        [
            ("reuters.com", 0.75),
            ("apnews.com", 0.75),
            ("bbc.co.uk", 0.75),
            ("cnn.com", 0.60),
            ("foxnews.com", 0.60),
            ("unknownblog.xyz", 0.40),
            ("", 0.40),
        ],
    )
    def test_domain_confidence(self, domain: str, expected: float):
        result = GDELTSource._compute_confidence({"domain": domain})
        assert result == expected


class TestDateParsing:
    @pytest.mark.parametrize(
        "raw,expected_year",
        [
            ("20240215T083000Z", 2024),
            ("20240215083000", 2024),
            ("2024-02-15T08:30:00Z", 2024),
            ("2024-02-15T08:30:00", 2024),
            ("2024-02-15 08:30:00", 2024),
            ("20240215", 2024),
        ],
    )
    def test_known_formats(self, raw: str, expected_year: int):
        result = GDELTSource._parse_datetime(raw)
        assert result.year == expected_year
        assert result.tzinfo == timezone.utc

    def test_empty_string_returns_now(self):
        result = GDELTSource._parse_datetime("")
        assert (datetime.now(timezone.utc) - result).total_seconds() < 5

    def test_garbage_returns_now(self):
        result = GDELTSource._parse_datetime("not-a-date-at-all")
        assert (datetime.now(timezone.utc) - result).total_seconds() < 5


class TestToneParsing:
    def test_full_tone_string(self):
        result = GDELTSource._parse_tone("-5.2,1.3,6.5,7.8,12.1,3.2,450")
        assert result["tone"] == pytest.approx(-5.2)
        assert result["positive_score"] == pytest.approx(1.3)
        assert result["word_count"] == pytest.approx(450)

    def test_empty_tone(self):
        assert GDELTSource._parse_tone("") == {}

    def test_partial_tone(self):
        result = GDELTSource._parse_tone("-3.1,2.0")
        assert result["tone"] == pytest.approx(-3.1)
        assert "word_count" not in result
