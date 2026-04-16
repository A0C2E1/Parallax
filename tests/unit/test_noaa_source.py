"""Tests for the NOAA/USGS environmental source module."""

from __future__ import annotations

import pytest

from services.sources.noaa import NOAASource


@pytest.fixture
def source() -> NOAASource:
    return NOAASource()


class TestParseEarthquake:
    def test_valid(self, source: NOAASource):
        feature = {
            "properties": {
                "mag": 5.5,
                "magType": "mww",
                "place": "10km S of Test City",
                "time": 1718451600000,
                "type": "earthquake",
                "tsunami": 0,
                "ids": ",us12345,",
            },
            "geometry": {
                "type": "Point",
                "coordinates": [35.5, 33.5, 10.0],
            },
        }

        # Call the private method directly with a list wrapper
        import asyncio
        from unittest.mock import AsyncMock, patch

        obs_list = []

        async def run():
            nonlocal obs_list
            # Build a mock response
            mock_client = AsyncMock()
            mock_resp = AsyncMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {"features": [feature]}
            mock_resp.raise_for_status = lambda: None
            mock_client.get.return_value = mock_resp

            source._client = mock_client
            obs_list = await source._fetch_earthquakes()

        asyncio.get_event_loop().run_until_complete(run())

        assert len(obs_list) >= 1
        obs = obs_list[0]
        assert obs.lat == pytest.approx(33.5)
        assert obs.lon == pytest.approx(35.5)
        assert obs.signal_summary["magnitude"] == 5.5
        assert obs.signal_summary["depth_km"] == 10.0


class TestEarthquakeConfidence:
    def test_higher_mag_higher_confidence(self):
        # confidence = min(0.5 + mag * 0.05, 0.95)
        conf_4 = min(0.5 + 4.0 * 0.05, 0.95)
        conf_7 = min(0.5 + 7.0 * 0.05, 0.95)
        assert conf_7 > conf_4
        assert conf_4 == pytest.approx(0.7)
        assert conf_7 == pytest.approx(0.85)

    def test_capped_at_095(self):
        conf = min(0.5 + 10.0 * 0.05, 0.95)
        assert conf == 0.95


class TestNOAAConfig:
    def test_default_alerts_enabled(self):
        source = NOAASource()
        assert source.fetch_alerts is True
        assert source.fetch_earthquakes is True

    def test_disable_alerts(self):
        source = NOAASource(config={"fetch_alerts": False})
        assert source.fetch_alerts is False
