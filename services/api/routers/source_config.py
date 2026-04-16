"""Runtime source configuration management.

Allows operators to adjust source parameters without restarting services.
Configurations are persisted to Redis and read by the sweep runner before
each cycle.
"""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from services.api.auth import Role, get_current_user, require_role
from services.api.deps import get_redis
from services.shared.schemas import SourceType

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/sources/config", tags=["source_config"])

REDIS_PREFIX = "source_config:"

# All known source types with default configuration
DEFAULT_CONFIGS = {
    "api_acled": {"enabled": True, "sweep_interval_seconds": 900, "description": "ACLED armed conflict"},
    "api_gdelt": {"enabled": True, "sweep_interval_seconds": 900, "description": "GDELT news/media"},
    "api_firms": {"enabled": True, "sweep_interval_seconds": 900, "description": "NASA FIRMS thermal"},
    "api_adsb": {"enabled": True, "sweep_interval_seconds": 900, "description": "OpenSky ADS-B"},
    "iss_ephemeris": {"enabled": True, "sweep_interval_seconds": 900, "description": "CelesTrak orbital"},
    "api_ais": {"enabled": True, "sweep_interval_seconds": 900, "description": "AIS maritime"},
    "api_radiation": {"enabled": True, "sweep_interval_seconds": 900, "description": "Safecast radiation"},
    "api_noaa": {"enabled": True, "sweep_interval_seconds": 900, "description": "NOAA/USGS environmental"},
    "api_gps_jamming": {"enabled": True, "sweep_interval_seconds": 900, "description": "GPS jamming (derived)"},
    "wifi_csi": {"enabled": True, "sweep_interval_seconds": 0, "description": "ESP32 WiFi CSI (real-time)"},
    "rf_flipper": {"enabled": True, "sweep_interval_seconds": 0, "description": "Flipper Zero RF (real-time)"},
    "sdr_hackrf": {"enabled": False, "sweep_interval_seconds": 900, "description": "HackRF SDR"},
    "sdr_kraken": {"enabled": False, "sweep_interval_seconds": 900, "description": "KrakenSDR DF"},
}


# ---------------------------------------------------------------------------
# Request/response models
# ---------------------------------------------------------------------------

class SourceConfigUpdate(BaseModel):
    enabled: bool | None = None
    sweep_interval_seconds: int | None = None
    bbox: dict | None = None
    custom_params: dict | None = None


class SourceConfigRead(BaseModel):
    source_type: str
    enabled: bool
    sweep_interval_seconds: int
    description: str
    bbox: dict | None = None
    custom_params: dict | None = None


class TestResult(BaseModel):
    source_type: str
    success: bool
    observation_count: int = 0
    error: str = ""
    sample: dict | None = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _get_config(source_type: str) -> dict:
    """Get merged config: defaults + Redis overrides."""
    defaults = DEFAULT_CONFIGS.get(source_type, {
        "enabled": True, "sweep_interval_seconds": 900, "description": source_type,
    })
    config = dict(defaults)

    try:
        r = await get_redis()
        raw = await r.get(f"{REDIS_PREFIX}{source_type}")
        if raw:
            overrides = json.loads(raw)
            config.update(overrides)
    except Exception:
        pass

    config["source_type"] = source_type
    return config


async def _set_config(source_type: str, updates: dict):
    """Persist config overrides to Redis."""
    try:
        r = await get_redis()
        existing = {}
        raw = await r.get(f"{REDIS_PREFIX}{source_type}")
        if raw:
            existing = json.loads(raw)
        existing.update({k: v for k, v in updates.items() if v is not None})
        await r.set(f"{REDIS_PREFIX}{source_type}", json.dumps(existing))
    except Exception as exc:
        logger.error("Failed to persist source config: %s", exc)
        raise HTTPException(500, f"Failed to save config: {exc}")


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/", response_model=list[SourceConfigRead],
            summary="List all source configurations",
            description="Current configuration for each registered source, including "
                        "enabled state, sweep interval, and any overrides.")
async def list_source_configs(_user: dict = Depends(get_current_user)):
    configs = []
    for source_type in DEFAULT_CONFIGS:
        config = await _get_config(source_type)
        configs.append(SourceConfigRead(**config))
    return configs


@router.get("/{source_type}", response_model=SourceConfigRead,
            summary="Get source configuration",
            responses={404: {"description": "Unknown source type"}})
async def get_source_config(source_type: str):
    if source_type not in DEFAULT_CONFIGS:
        raise HTTPException(404, f"Unknown source type: {source_type}")
    config = await _get_config(source_type)
    return SourceConfigRead(**config)


@router.put("/{source_type}", response_model=SourceConfigRead,
            summary="Update source configuration",
            description="Modify source parameters. Changes take effect on the next sweep cycle. "
                        "Persisted to Redis across restarts.",
            responses={404: {"description": "Unknown source type"}})
async def update_source_config(source_type: str, body: SourceConfigUpdate, _user: dict = Depends(require_role(Role.OPERATOR))):
    if source_type not in DEFAULT_CONFIGS:
        raise HTTPException(404, f"Unknown source type: {source_type}")

    updates = body.model_dump(exclude_none=True)
    await _set_config(source_type, updates)

    logger.info("Source config updated: %s → %s", source_type, updates)
    config = await _get_config(source_type)
    return SourceConfigRead(**config)


@router.post("/{source_type}/enable",
             summary="Enable source",
             responses={404: {"description": "Unknown source type"}})
async def enable_source(source_type: str, _user: dict = Depends(require_role(Role.OPERATOR))):
    if source_type not in DEFAULT_CONFIGS:
        raise HTTPException(404, f"Unknown source type: {source_type}")
    await _set_config(source_type, {"enabled": True})
    logger.info("Source enabled: %s", source_type)
    return {"source_type": source_type, "enabled": True}


@router.post("/{source_type}/disable",
             summary="Disable source",
             description="Source will be skipped on the next sweep cycle.",
             responses={404: {"description": "Unknown source type"}})
async def disable_source(source_type: str, _user: dict = Depends(require_role(Role.OPERATOR))):
    if source_type not in DEFAULT_CONFIGS:
        raise HTTPException(404, f"Unknown source type: {source_type}")
    await _set_config(source_type, {"enabled": False})
    logger.info("Source disabled: %s", source_type)
    return {"source_type": source_type, "enabled": False}


@router.post("/{source_type}/test", response_model=TestResult,
             summary="Test source fetch",
             description="Run a single test fetch. Does not persist observations — "
                         "just tests connectivity and returns sample data.",
             responses={404: {"description": "Unknown source type"}})
async def test_source(source_type: str, _user: dict = Depends(require_role(Role.OPERATOR))):
    if source_type not in DEFAULT_CONFIGS:
        raise HTTPException(404, f"Unknown source type: {source_type}")

    try:
        module = _get_source_module(source_type)
        if module is None:
            return TestResult(
                source_type=source_type, success=False,
                error="Source module not available",
            )

        observations = await module.fetch()
        sample = None
        if observations:
            obs = observations[0]
            sample = {
                "source_name": obs.source_name,
                "timestamp_start": obs.timestamp_start.isoformat() if obs.timestamp_start else None,
                "lat": obs.lat,
                "lon": obs.lon,
                "confidence_raw": obs.confidence_raw,
                "signal_summary_keys": list((obs.signal_summary or {}).keys()),
            }

        await module.close()

        return TestResult(
            source_type=source_type,
            success=True,
            observation_count=len(observations),
            sample=sample,
        )
    except Exception as exc:
        return TestResult(
            source_type=source_type, success=False,
            error=str(exc)[:200],
        )


def _get_source_module(source_type: str):
    """Instantiate a source module by type for testing."""
    import os

    try:
        if source_type == "api_acled":
            from services.sources.acled import ACLEDSource
            return ACLEDSource(config={
                "api_key": os.environ.get("ACLED_API_KEY", ""),
                "email": os.environ.get("ACLED_EMAIL", ""),
            })
        elif source_type == "api_gdelt":
            from services.sources.gdelt import GDELTSource
            return GDELTSource()
        elif source_type == "api_firms":
            from services.sources.firms import FIRMSSource
            return FIRMSSource(config={"map_key": os.environ.get("FIRMS_MAP_KEY", "")})
        elif source_type == "api_adsb":
            from services.sources.opensky import OpenSkySource
            return OpenSkySource()
        elif source_type == "iss_ephemeris":
            from services.sources.celestrak import CelesTrakSource
            return CelesTrakSource()
        elif source_type == "api_radiation":
            from services.sources.radiation import RadiationSource
            return RadiationSource()
        elif source_type == "api_noaa":
            from services.sources.noaa import NOAASource
            return NOAASource()
    except ImportError:
        pass
    return None
