"""Factory functions for creating correlation test scenarios.

Provides pre-built observation sets for chain detection, pattern matching,
recurrence detection, and escalation tracking tests.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from services.shared.schemas import ObservationRead, SourceType

# ---------------------------------------------------------------------------
# Low-level observation builders (for source types missing from observations.py)
# ---------------------------------------------------------------------------


def make_ais_observation(
    lat: float = 33.0,
    lon: float = 35.0,
    timestamp: datetime | None = None,
    mmsi: str = "123456789",
    speed: float = 12.0,
    confidence: float = 0.80,
) -> ObservationRead:
    ts = timestamp or datetime(2024, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
    return ObservationRead(
        observation_id=uuid4(),
        source_type=SourceType.API_AIS,
        source_name="ais_feed",
        timestamp_start=ts,
        lat=lat,
        lon=lon,
        confidence_raw=confidence,
        signal_summary={
            "mmsi": mmsi,
            "speed_knots": speed,
            "heading": 90.0,
            "vessel_type": "cargo",
        },
        metadata={},
        ingested_at=ts,
    )


def make_gps_jamming_observation(
    lat: float = 34.0,
    lon: float = 36.0,
    timestamp: datetime | None = None,
    affected_aircraft: int = 5,
    confidence: float = 0.85,
) -> ObservationRead:
    ts = timestamp or datetime(2024, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
    return ObservationRead(
        observation_id=uuid4(),
        source_type=SourceType.API_GPS_JAMMING,
        source_name="gpsjam",
        timestamp_start=ts,
        lat=lat,
        lon=lon,
        confidence_raw=confidence,
        signal_summary={
            "affected_aircraft": affected_aircraft,
            "degradation_ratio": 0.65,
            "zone_radius_km": 120,
        },
        metadata={},
        ingested_at=ts,
    )


# ---------------------------------------------------------------------------
# Chain scenarios
# ---------------------------------------------------------------------------


def make_chain_scenario(template_id: str = "missile_strike_pattern") -> list[ObservationRead]:
    """Create observations matching the given chain template.

    Returns a list of ObservationRead objects forming a plausible chain.
    """
    from tests.fixtures.observations import (
        make_acled_observation,
        make_adsb_observation,
        make_firms_observation,
    )

    t0 = datetime(2024, 6, 15, 10, 0, 0, tzinfo=timezone.utc)
    base_lat, base_lon = 50.45, 30.52

    if template_id == "missile_strike_pattern":
        # conflict -> thermal -> conflict (within 30 km, <4h)
        return [
            make_acled_observation(
                lat=base_lat, lon=base_lon, timestamp=t0,
                event_type="Explosions/Remote violence",
                sub_event_type="missile",
                fatalities=3, confidence=0.85,
            ),
            make_firms_observation(
                lat=base_lat + 0.05, lon=base_lon + 0.03,
                timestamp=t0 + timedelta(hours=1),
                frp=350.0, confidence="high",
            ),
            make_acled_observation(
                lat=base_lat + 0.02, lon=base_lon + 0.01,
                timestamp=t0 + timedelta(hours=1, minutes=30),
                event_type="Explosions/Remote violence",
                sub_event_type="explosion",
                fatalities=0, confidence=0.75,
            ),
        ]

    if template_id == "ew_precursor":
        # electronic_warfare -> flight -> conflict
        return [
            make_gps_jamming_observation(
                lat=base_lat, lon=base_lon, timestamp=t0,
            ),
            make_adsb_observation(
                lat=base_lat + 0.3, lon=base_lon + 0.2,
                timestamp=t0 + timedelta(hours=1),
            ),
            make_acled_observation(
                lat=base_lat + 0.2, lon=base_lon + 0.1,
                timestamp=t0 + timedelta(hours=6),
                confidence=0.70,
            ),
        ]

    if template_id == "maritime_incident":
        # maritime -> conflict -> flight
        return [
            make_ais_observation(
                lat=33.0, lon=35.0, timestamp=t0,
            ),
            make_acled_observation(
                lat=33.1, lon=35.1,
                timestamp=t0 + timedelta(hours=6),
                confidence=0.70,
            ),
            make_adsb_observation(
                lat=33.2, lon=35.2,
                timestamp=t0 + timedelta(hours=10),
            ),
        ]

    # Fallback: generic two-link conflict → thermal
    return [
        make_acled_observation(
            lat=base_lat, lon=base_lon, timestamp=t0, confidence=0.80,
        ),
        make_firms_observation(
            lat=base_lat + 0.02, lon=base_lon + 0.01,
            timestamp=t0 + timedelta(hours=2),
        ),
    ]


def make_non_matching_scenario() -> list[ObservationRead]:
    """Observations that should NOT form any chain (too far apart / wrong order)."""
    from tests.fixtures.observations import make_acled_observation, make_firms_observation

    t0 = datetime(2024, 6, 15, 10, 0, 0, tzinfo=timezone.utc)
    return [
        make_acled_observation(
            lat=10.0, lon=10.0, timestamp=t0, confidence=0.60,
        ),
        make_firms_observation(
            lat=55.0, lon=80.0,
            timestamp=t0 + timedelta(hours=100),
            frp=10.0,
        ),
    ]


# ---------------------------------------------------------------------------
# Recurrence scenarios
# ---------------------------------------------------------------------------


def make_recurring_scenario(
    period_hours: float = 24,
    n_periods: int = 7,
    base_lat: float = 50.0,
    base_lon: float = 30.0,
    events_per_period: int = 3,
) -> list[ObservationRead]:
    """Create observations with known periodicity.

    Places ``events_per_period`` observations at the start of each period,
    at the same grid cell, for ``n_periods`` consecutive periods.
    """
    from tests.fixtures.observations import make_acled_observation, make_firms_observation

    t0 = datetime(2024, 6, 1, 3, 0, 0, tzinfo=timezone.utc)
    period = timedelta(hours=period_hours)
    obs = []

    for i in range(n_periods):
        period_start = t0 + period * i
        for j in range(events_per_period):
            # Slight jitter within 1 hour
            ts = period_start + timedelta(minutes=j * 15)
            lat = base_lat + (j * 0.01)
            lon = base_lon + (j * 0.01)
            if j % 2 == 0:
                obs.append(make_acled_observation(lat=lat, lon=lon, timestamp=ts))
            else:
                obs.append(make_firms_observation(lat=lat, lon=lon, timestamp=ts))

    return obs


# ---------------------------------------------------------------------------
# Escalation scenarios
# ---------------------------------------------------------------------------


def make_escalation_scenario(
    baseline_rate: float = 2.0,
    current_rate: float = 10.0,
    base_lat: float = 50.0,
    base_lon: float = 30.0,
    baseline_days: float = 14.0,
    current_hours: float = 48.0,
) -> list[ObservationRead]:
    """Create observations simulating an escalation (or de-escalation).

    Generates ``baseline_rate`` events/day over the baseline window and
    ``current_rate`` events/day over the current window. All observations
    are placed in the same grid cell.
    """
    from tests.fixtures.observations import make_acled_observation, make_firms_observation

    now = datetime.now(timezone.utc)
    current_start = now - timedelta(hours=current_hours)
    baseline_start = now - timedelta(days=baseline_days) - timedelta(hours=current_hours)
    baseline_end = current_start

    obs = []

    # Baseline observations
    baseline_total = int(baseline_rate * baseline_days)
    baseline_span = (baseline_end - baseline_start).total_seconds()
    for i in range(baseline_total):
        frac = i / max(baseline_total - 1, 1)
        ts = baseline_start + timedelta(seconds=frac * baseline_span)
        obs.append(make_acled_observation(lat=base_lat, lon=base_lon, timestamp=ts))

    # Current window observations
    current_total = int(current_rate * (current_hours / 24))
    current_span = timedelta(hours=current_hours).total_seconds()
    for i in range(current_total):
        frac = i / max(current_total - 1, 1)
        ts = current_start + timedelta(seconds=frac * current_span)
        if i % 3 == 0:
            obs.append(make_firms_observation(lat=base_lat, lon=base_lon, timestamp=ts))
        else:
            obs.append(make_acled_observation(lat=base_lat, lon=base_lon, timestamp=ts))

    return obs
