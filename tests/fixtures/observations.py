"""Factory functions for creating realistic test observations.

Each function returns a properly constructed ``ObservationRead`` with
plausible ``signal_summary`` and ``metadata`` for rule evaluation tests.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from services.shared.schemas import ObservationRead, SourceType


def make_acled_observation(
    lat: float = 50.45,
    lon: float = 30.52,
    timestamp: datetime | None = None,
    fatalities: int = 0,
    event_type: str = "Battles",
    sub_event_type: str = "Armed clash",
    country: str = "Ukraine",
    location: str = "Kharkiv",
    confidence: float = 0.75,
) -> ObservationRead:
    ts = timestamp or datetime(2024, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
    return ObservationRead(
        observation_id=uuid4(),
        source_type=SourceType.API_ACLED,
        source_name="acled_conflict",
        timestamp_start=ts,
        lat=lat,
        lon=lon,
        confidence_raw=confidence,
        signal_summary={
            "event_type": event_type,
            "sub_event_type": sub_event_type,
            "fatalities": fatalities,
            "country": country,
            "location": location,
            "actor1": "Test Actor 1",
            "actor2": "Test Actor 2",
        },
        metadata={"acled_data_id": str(uuid4())[:8]},
        ingested_at=ts,
    )


def make_firms_observation(
    lat: float = 50.45,
    lon: float = 30.52,
    timestamp: datetime | None = None,
    frp: float = 50.0,
    confidence: str = "nominal",
    brightness: float = 345.0,
) -> ObservationRead:
    ts = timestamp or datetime(2024, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
    return ObservationRead(
        observation_id=uuid4(),
        source_type=SourceType.API_FIRMS,
        source_name="nasa_firms_thermal",
        timestamp_start=ts,
        lat=lat,
        lon=lon,
        confidence_raw=0.6 if confidence == "nominal" else 0.85,
        signal_summary={
            "fire_radiative_power_MW": frp,
            "brightness_ti4_K": brightness,
            "confidence": confidence,
            "satellite": "N",
            "instrument": "VIIRS",
            "daynight": "N",
        },
        metadata={"satellite": "N", "instrument": "VIIRS"},
        ingested_at=ts,
    )


def make_gdelt_observation(
    lat: float = 50.45,
    lon: float = 30.52,
    timestamp: datetime | None = None,
    domain: str = "reuters.com",
    tone: float = -5.0,
) -> ObservationRead:
    ts = timestamp or datetime(2024, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
    return ObservationRead(
        observation_id=uuid4(),
        source_type=SourceType.API_GDELT,
        source_name="gdelt_events",
        timestamp_start=ts,
        lat=lat,
        lon=lon,
        confidence_raw=0.75 if "reuters" in domain else 0.40,
        signal_summary={
            "name": "Test GDELT headline",
            "domain": domain,
            "url": f"https://{domain}/article/test",
            "tone": {"tone": tone},
        },
        metadata={"gdelt_domain": domain},
        ingested_at=ts,
    )


def make_adsb_observation(
    lat: float = 50.45,
    lon: float = 30.52,
    timestamp: datetime | None = None,
    callsign: str = "TEST01",
    altitude: float = 10000.0,
) -> ObservationRead:
    ts = timestamp or datetime(2024, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
    return ObservationRead(
        observation_id=uuid4(),
        source_type=SourceType.API_ADSB,
        source_name="opensky",
        timestamp_start=ts,
        lat=lat,
        lon=lon,
        altitude_m=altitude,
        confidence_raw=0.90,
        signal_summary={
            "callsign": callsign,
            "icao24": "abc123",
            "velocity": 250.0,
            "heading": 180.0,
        },
        metadata={},
        ingested_at=ts,
    )


def make_csi_observation(
    timestamp: datetime | None = None,
    node_id: str = "esp32-csi-01",
    rssi: int = -45,
) -> ObservationRead:
    ts = timestamp or datetime(2024, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
    return ObservationRead(
        observation_id=uuid4(),
        source_type=SourceType.WIFI_CSI,
        source_name=f"esp32-csi-{node_id}",
        timestamp_start=ts,
        lat=None,
        lon=None,
        confidence_raw=0.70,
        signal_summary={
            "num_subcarriers": 64,
            "rssi": rssi,
            "noise_floor": -90,
            "node_id": node_id,
        },
        metadata={"node_id": node_id},
        ingested_at=ts,
    )


def make_radiation_observation(
    lat: float = 50.45,
    lon: float = 30.52,
    timestamp: datetime | None = None,
    dose_rate: float = 120.0,
) -> ObservationRead:
    ts = timestamp or datetime(2024, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
    return ObservationRead(
        observation_id=uuid4(),
        source_type=SourceType.API_RADIATION,
        source_name="radiation",
        timestamp_start=ts,
        lat=lat,
        lon=lon,
        confidence_raw=0.80,
        signal_summary={"dose_rate_nsvh": dose_rate},
        metadata={},
        ingested_at=ts,
    )
