"""Pydantic v2 schemas — serialization layer for inter-service communication.

These mirror the ORM models in services.db.models but are decoupled from
SQLAlchemy. Used for API transport, validation, and queue payloads.
"""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class SourceType(str, enum.Enum):
    RF_FLIPPER = "rf_flipper"
    WIFI_CSI = "wifi_csi"
    HISTORICAL_CONFLICT = "historical_conflict"
    ISS_EPHEMERIS = "iss_ephemeris"
    SDR_HACKRF = "sdr_hackrf"
    SDR_KRAKEN = "sdr_kraken"
    API_ACLED = "api_acled"
    API_GDELT = "api_gdelt"
    API_FIRMS = "api_firms"
    API_ADSB = "api_adsb"
    API_AIS = "api_ais"
    API_GPS_JAMMING = "api_gps_jamming"
    API_RADIATION = "api_radiation"
    API_NOAA = "api_noaa"
    API_EXTERNAL = "api_external"


class AlertTier(str, enum.Enum):
    FLASH = "flash"
    PRIORITY = "priority"
    ROUTINE = "routine"


class EventStatus(str, enum.Enum):
    TENTATIVE = "tentative"
    UNDER_REVIEW = "under_review"
    REVIEWED = "reviewed"
    DISMISSED = "dismissed"
    CONFIRMED_HISTORICAL_MATCH = "confirmed_historical_match"
    ESCALATED = "escalated"


class CertaintyGrade(str, enum.Enum):
    CONFIRMED = "confirmed"
    PROBABLE = "probable"
    REPORTED = "reported"
    UNVERIFIED = "unverified"


class HealthStatus(str, enum.Enum):
    ONLINE = "online"
    DEGRADED = "degraded"
    OFFLINE = "offline"


# ---------------------------------------------------------------------------
# ISS Geometry (embedded sub-model)
# ---------------------------------------------------------------------------

class ISSGeometry(BaseModel):
    iss_lat: float
    iss_lon: float
    iss_alt_km: float
    slant_range_km: float
    elevation_angle_deg: float
    ground_track_dist_km: float
    time_in_view_s: float
    solar_elevation_deg: float
    solar_angle_iss_deg: float
    observability_score: float = Field(ge=0.0, le=1.0)
    sensor_footprint_km2: float


# ---------------------------------------------------------------------------
# Observation
# ---------------------------------------------------------------------------

class ObservationCreate(BaseModel):
    source_type: SourceType
    source_name: str
    timestamp_start: datetime
    timestamp_end: datetime | None = None
    lat: float | None = None
    lon: float | None = None
    altitude_m: float | None = None
    raw_payload_ref: str | None = None
    signal_summary: dict | None = None
    confidence_raw: float | None = Field(default=None, ge=0.0, le=1.0)
    metadata: dict | None = None
    sweep_id: str | None = None

    @field_validator("lat")
    @classmethod
    def _validate_lat(cls, v: float | None) -> float | None:
        if v is not None and (v < -90 or v > 90):
            raise ValueError("Latitude must be between -90 and 90")
        return v

    @field_validator("lon")
    @classmethod
    def _validate_lon(cls, v: float | None) -> float | None:
        if v is not None and (v < -180 or v > 180):
            raise ValueError("Longitude must be between -180 and 180")
        return v

    @field_validator("source_name")
    @classmethod
    def _sanitize_source_name(cls, v: str) -> str:
        from services.api.validation import sanitize_string
        return sanitize_string(v, 200) or v

    @field_validator("raw_payload_ref")
    @classmethod
    def _validate_payload_ref(cls, v: str | None) -> str | None:
        from services.api.validation import validate_path_ref
        return validate_path_ref(v)

    @field_validator("signal_summary")
    @classmethod
    def _sanitize_signal_summary(cls, v: dict | None) -> dict | None:
        from services.api.validation import sanitize_jsonb
        return sanitize_jsonb(v)

    @field_validator("metadata")
    @classmethod
    def _sanitize_metadata(cls, v: dict | None) -> dict | None:
        from services.api.validation import sanitize_jsonb
        return sanitize_jsonb(v)


class ObservationRead(ObservationCreate):
    observation_id: UUID
    ingested_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# CandidateEvent
# ---------------------------------------------------------------------------

class CandidateEventCreate(BaseModel):
    event_type_candidate: str
    alert_tier: AlertTier = AlertTier.ROUTINE
    time_window_start: datetime
    time_window_end: datetime
    lat: float | None = None
    lon: float | None = None
    location_radius_m: float | None = None
    source_count: int = 1
    domain_count: int = 1
    supporting_observations: list[UUID] | None = None
    confidence_score: float = Field(ge=0.0, le=1.0)
    model_version: str
    explanation_summary: str | None = None
    explanation_detail: dict | None = None

    @field_validator("lat")
    @classmethod
    def _validate_lat(cls, v: float | None) -> float | None:
        if v is not None and (v < -90 or v > 90):
            raise ValueError("Latitude must be between -90 and 90")
        return v

    @field_validator("lon")
    @classmethod
    def _validate_lon(cls, v: float | None) -> float | None:
        if v is not None and (v < -180 or v > 180):
            raise ValueError("Longitude must be between -180 and 180")
        return v

    @field_validator("explanation_summary")
    @classmethod
    def _sanitize_summary(cls, v: str | None) -> str | None:
        from services.api.validation import sanitize_string
        return sanitize_string(v) if v else v

    @field_validator("explanation_detail")
    @classmethod
    def _sanitize_detail(cls, v: dict | None) -> dict | None:
        from services.api.validation import sanitize_jsonb
        return sanitize_jsonb(v)


class CandidateEventRead(CandidateEventCreate):
    event_id: UUID
    status: EventStatus
    operator_notes: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# HistoricalReferenceEvent
# ---------------------------------------------------------------------------

class HistoricalReferenceEventCreate(BaseModel):
    event_label: str
    datetime: datetime
    lat: float
    lon: float
    event_class: str
    target_class: str | None = None
    weapon_class: str | None = None
    source_provenance: str
    certainty_grade: CertaintyGrade
    iss_geometry: dict | None = None
    metadata: dict | None = None

    @field_validator("lat")
    @classmethod
    def _validate_lat(cls, v: float) -> float:
        if v < -90 or v > 90:
            raise ValueError("Latitude must be between -90 and 90")
        return v

    @field_validator("lon")
    @classmethod
    def _validate_lon(cls, v: float) -> float:
        if v < -180 or v > 180:
            raise ValueError("Longitude must be between -180 and 180")
        return v

    @field_validator("event_label")
    @classmethod
    def _sanitize_label(cls, v: str) -> str:
        from services.api.validation import sanitize_string
        return sanitize_string(v, 500) or v

    @field_validator("iss_geometry")
    @classmethod
    def _sanitize_iss_geom(cls, v: dict | None) -> dict | None:
        from services.api.validation import sanitize_jsonb
        return sanitize_jsonb(v)

    @field_validator("metadata")
    @classmethod
    def _sanitize_metadata(cls, v: dict | None) -> dict | None:
        from services.api.validation import sanitize_jsonb
        return sanitize_jsonb(v)


# ---------------------------------------------------------------------------
# SensorNode
# ---------------------------------------------------------------------------

class SensorNodeRead(BaseModel):
    node_id: str
    device_type: str
    hostname: str
    role: list[str]
    health_status: HealthStatus
    last_heartbeat: datetime | None = None
    software_version: str | None = None

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Sweep
# ---------------------------------------------------------------------------

class SweepResult(BaseModel):
    sweep_id: str
    started_at: datetime
    completed_at: datetime | None = None
    sources_queried: list[str]
    sources_succeeded: list[str] = []
    sources_failed: list[str] = []
    observation_count: int = 0
    observations: list[ObservationCreate] = []
