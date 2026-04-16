"""Live connectivity tests for newly implemented source modules.

These make REAL API calls. Marked ``@pytest.mark.integration``.

Run explicitly::

    pytest tests/integration/test_live_sources.py -v -m integration
"""

from __future__ import annotations

import os
import socket

import pytest

_no_network = False
try:
    socket.getaddrinfo("opensky-network.org", 443, socket.AF_INET)
except socket.gaierror:
    _no_network = True


@pytest.mark.integration
@pytest.mark.skipif(_no_network, reason="No network")
@pytest.mark.asyncio
async def test_opensky_live():
    """Fetch aircraft from OpenSky (anonymous, no auth)."""
    from services.sources.opensky import OpenSkySource

    source = OpenSkySource(config={
        "bbox": {"lamin": 40, "lamax": 41, "lomin": -74, "lomax": -73},
    })
    try:
        obs = await source.fetch()
        assert isinstance(obs, list)
        # NYC area usually has traffic
        if obs:
            assert obs[0].signal_summary["icao24"]
    finally:
        await source.close()


@pytest.mark.integration
@pytest.mark.skipif(_no_network, reason="No network")
@pytest.mark.asyncio
async def test_radiation_live():
    """Fetch measurements from Safecast (free, no auth)."""
    from services.sources.radiation import RadiationSource

    source = RadiationSource(config={"days_lookback": 1})
    try:
        obs = await source.fetch()
        assert isinstance(obs, list)
        if obs:
            assert obs[0].signal_summary.get("usv_per_hour") is not None
    finally:
        await source.close()


@pytest.mark.integration
@pytest.mark.skipif(_no_network, reason="No network")
@pytest.mark.asyncio
async def test_noaa_earthquakes_live():
    """Fetch earthquakes from USGS (free, no auth)."""
    from services.sources.noaa import NOAASource

    source = NOAASource(config={
        "fetch_alerts": False,
        "fetch_earthquakes": True,
        "min_earthquake_magnitude": 4.0,
    })
    try:
        obs = await source.fetch()
        assert isinstance(obs, list)
        if obs:
            assert obs[0].signal_summary.get("magnitude") is not None
    finally:
        await source.close()


@pytest.mark.integration
@pytest.mark.skipif(_no_network, reason="No network")
@pytest.mark.asyncio
async def test_opensky_health():
    from services.sources.opensky import OpenSkySource

    source = OpenSkySource()
    try:
        assert await source.health_check() is True
    finally:
        await source.close()


@pytest.mark.integration
@pytest.mark.skipif(_no_network, reason="No network")
@pytest.mark.asyncio
async def test_radiation_health():
    from services.sources.radiation import RadiationSource

    source = RadiationSource()
    try:
        assert await source.health_check() is True
    finally:
        await source.close()


@pytest.mark.integration
@pytest.mark.skipif(_no_network, reason="No network")
@pytest.mark.asyncio
async def test_noaa_health():
    from services.sources.noaa import NOAASource

    source = NOAASource()
    try:
        assert await source.health_check() is True
    finally:
        await source.close()
