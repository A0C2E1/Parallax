"""Live connectivity tests for source modules.

These tests make REAL API calls. They are marked with ``@pytest.mark.integration``
and are skipped automatically when network is unavailable or required credentials
are missing.

Run explicitly::

    pytest tests/integration/test_source_connectivity.py -v -m integration
"""

from __future__ import annotations

import os
import socket

import pytest

# ---------------------------------------------------------------------------
# Skip helpers
# ---------------------------------------------------------------------------

def _has_network() -> bool:
    """Quick check: can we resolve a well-known hostname?"""
    try:
        socket.getaddrinfo("api.gdeltproject.org", 443, socket.AF_INET)
        return True
    except socket.gaierror:
        return False


_no_network = not _has_network()
_no_acled = not (os.environ.get("ACLED_API_KEY") and os.environ.get("ACLED_EMAIL"))
_no_firms = not os.environ.get("FIRMS_MAP_KEY")


# ---------------------------------------------------------------------------
# GDELT (free, no auth)
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.skipif(_no_network, reason="No network connectivity")
@pytest.mark.asyncio
async def test_gdelt_live_fetch():
    """Fetch real events from GDELT — should return at least one observation."""
    from services.sources.gdelt import GDELTSource

    source = GDELTSource(config={"max_records": 5, "timespan": "1h"})
    try:
        observations = await source.fetch()
        # GDELT usually has data; 0 is possible but unlikely for 1 h window
        assert isinstance(observations, list)
        if observations:
            obs = observations[0]
            assert obs.source_type.value == "api_gdelt"
            assert obs.lat is not None
            assert obs.lon is not None
    finally:
        await source.close()


@pytest.mark.integration
@pytest.mark.skipif(_no_network, reason="No network connectivity")
@pytest.mark.asyncio
async def test_gdelt_live_health():
    from services.sources.gdelt import GDELTSource

    source = GDELTSource()
    try:
        assert await source.health_check() is True
    finally:
        await source.close()


# ---------------------------------------------------------------------------
# CelesTrak (free, no auth)
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.skipif(_no_network, reason="No network connectivity")
@pytest.mark.asyncio
async def test_celestrak_live_fetch():
    """Fetch ISS TLE from CelesTrak — should return observations."""
    from services.sources.celestrak import CelesTrakSource

    source = CelesTrakSource(config={
        "groups": ["iss"],
        "compute_positions": False,  # skip propagation for speed
    })
    try:
        observations = await source.fetch()
        assert len(observations) >= 1

        iss_obs = observations[0]
        assert iss_obs.source_type.value == "iss_ephemeris"
        assert iss_obs.signal_summary["object_name"] == "ISS (ZARYA)"
        assert iss_obs.signal_summary["tle_line1"] != ""

        # If position was computed, verify altitude
        if iss_obs.altitude_m is not None:
            alt_km = iss_obs.altitude_m / 1000.0
            assert 300.0 < alt_km < 500.0
    finally:
        await source.close()


@pytest.mark.integration
@pytest.mark.skipif(_no_network, reason="No network connectivity")
@pytest.mark.asyncio
async def test_celestrak_live_health():
    from services.sources.celestrak import CelesTrakSource

    source = CelesTrakSource()
    try:
        assert await source.health_check() is True
    finally:
        await source.close()


# ---------------------------------------------------------------------------
# ACLED (requires credentials)
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.skipif(_no_network, reason="No network connectivity")
@pytest.mark.skipif(_no_acled, reason="ACLED_API_KEY / ACLED_EMAIL not set")
@pytest.mark.asyncio
async def test_acled_live_health():
    """If ACLED credentials are set, verify the API is reachable."""
    from services.sources.acled import ACLEDSource

    source = ACLEDSource()
    try:
        assert await source.health_check() is True
    finally:
        await source.close()


# ---------------------------------------------------------------------------
# NASA FIRMS (requires MAP_KEY)
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.skipif(_no_network, reason="No network connectivity")
@pytest.mark.skipif(_no_firms, reason="FIRMS_MAP_KEY not set")
@pytest.mark.asyncio
async def test_firms_live_health():
    """If FIRMS MAP_KEY is set, verify the API is reachable."""
    from services.sources.firms import FIRMSSource

    source = FIRMSSource()
    try:
        assert await source.health_check() is True
    finally:
        await source.close()
