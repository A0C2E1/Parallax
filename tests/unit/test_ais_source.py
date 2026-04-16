"""Tests for the AIS maritime source module."""

from __future__ import annotations

import pytest

from services.sources.ais import AISSource


@pytest.fixture
def source() -> AISSource:
    return AISSource(config={"api_key": "test_key"})


class TestParseAISMessage:
    def test_position_report(self, source: AISSource):
        msg = {
            "MessageType": "PositionReport",
            "MetaData": {
                "MMSI": 123456789,
                "ShipName": "TEST VESSEL",
                "latitude": 33.5,
                "longitude": 35.5,
            },
            "Message": {
                "PositionReport": {
                    "Sog": 12.5,
                    "Cog": 180.0,
                    "TrueHeading": 179,
                    "NavigationalStatus": 0,
                }
            },
        }
        obs = source._parse_message(msg)
        assert obs is not None
        assert obs.lat == pytest.approx(33.5)
        assert obs.lon == pytest.approx(35.5)
        assert obs.signal_summary["mmsi"] == "123456789"
        assert obs.signal_summary["speed_knots"] == 12.5

    def test_static_data(self, source: AISSource):
        msg = {
            "MessageType": "ShipStaticData",
            "MetaData": {
                "MMSI": 987654321,
                "ShipName": "CARGO SHIP",
                "latitude": 40.0,
                "longitude": 25.0,
            },
            "Message": {
                "ShipStaticData": {
                    "Type": 70,
                }
            },
        }
        obs = source._parse_message(msg)
        assert obs is not None
        assert obs.signal_summary["ship_type"] == 70

    def test_no_position(self, source: AISSource):
        msg = {
            "MessageType": "PositionReport",
            "MetaData": {"MMSI": 111},
            "Message": {"PositionReport": {}},
        }
        assert source._parse_message(msg) is None


class TestAISConfig:
    @pytest.mark.asyncio
    async def test_no_key_returns_empty(self):
        source = AISSource()  # no api_key
        result = await source.fetch()
        assert result == []

    @pytest.mark.asyncio
    async def test_health_check_no_key(self):
        source = AISSource()
        assert await source.health_check() is False

    @pytest.mark.asyncio
    async def test_health_check_with_key(self):
        source = AISSource(config={"api_key": "test"})
        assert await source.health_check() is True
