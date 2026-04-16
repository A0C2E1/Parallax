"""
orbital-sigint ORM models — v2 blueprint Section 6 data contract.

All tables use SQLAlchemy 2.0 declarative style with mapped_column / Mapped.
PostGIS geometry columns use GeoAlchemy2.
"""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any
from uuid import UUID

from geoalchemy2 import Geometry
from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    Float,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID as PG_UUID, VARCHAR
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
)


# ---------------------------------------------------------------------------
# Base
# ---------------------------------------------------------------------------

class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# Python enums mirroring PostgreSQL ENUM types
# ---------------------------------------------------------------------------

class SourceType(str, enum.Enum):
    rf_flipper = "rf_flipper"
    wifi_csi = "wifi_csi"
    historical_conflict = "historical_conflict"
    iss_ephemeris = "iss_ephemeris"
    sdr_hackrf = "sdr_hackrf"
    sdr_kraken = "sdr_kraken"
    api_acled = "api_acled"
    api_gdelt = "api_gdelt"
    api_firms = "api_firms"
    api_adsb = "api_adsb"
    api_ais = "api_ais"
    api_gps_jamming = "api_gps_jamming"
    api_radiation = "api_radiation"
    api_noaa = "api_noaa"
    api_external = "api_external"


class AlertTier(str, enum.Enum):
    flash = "flash"
    priority = "priority"
    routine = "routine"


class EventStatus(str, enum.Enum):
    tentative = "tentative"
    reviewed = "reviewed"
    dismissed = "dismissed"
    confirmed_historical_match = "confirmed_historical_match"


class CertaintyGrade(str, enum.Enum):
    confirmed = "confirmed"
    probable = "probable"
    reported = "reported"
    unverified = "unverified"


class HealthStatus(str, enum.Enum):
    online = "online"
    degraded = "degraded"
    offline = "offline"


# ---------------------------------------------------------------------------
# 1. Observation
# ---------------------------------------------------------------------------

class Observation(Base):
    __tablename__ = "observations"

    observation_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    source_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
    )
    source_name: Mapped[str] = mapped_column(VARCHAR(255), nullable=False)
    timestamp_start: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        index=True,
    )
    timestamp_end: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=True,
    )
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    altitude_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    geog = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=True),
        nullable=True,
    )
    raw_payload_ref: Mapped[str | None] = mapped_column(VARCHAR(1024), nullable=True)
    signal_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    confidence_raw: Mapped[float | None] = mapped_column(Float, nullable=True)
    metadata_: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", JSONB, nullable=True
    )
    sweep_id: Mapped[str | None] = mapped_column(VARCHAR(255), nullable=True, index=True)
    ingested_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )

    # relationships
    feature_vectors: Mapped[list[FeatureVector]] = relationship(
        back_populates="observation",
    )

    __table_args__ = (
        CheckConstraint(
            "confidence_raw IS NULL OR (confidence_raw >= 0.0 AND confidence_raw <= 1.0)",
            name="ck_observation_confidence_range",
        ),
        Index("ix_observation_source_timestamp", "source_type", "timestamp_start"),
    )


# ---------------------------------------------------------------------------
# 2. FeatureVector
# ---------------------------------------------------------------------------

class FeatureVector(Base):
    __tablename__ = "feature_vectors"

    feature_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    observation_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=True,
        index=True,
    )
    event_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=True,
        index=True,
    )
    feature_family: Mapped[str] = mapped_column(VARCHAR(100), nullable=False)
    vector: Mapped[list[float] | None] = mapped_column(ARRAY(Float), nullable=True)
    structured_values: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    extraction_method: Mapped[str] = mapped_column(VARCHAR(255), nullable=False)
    extracted_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )

    # relationships
    observation: Mapped[Observation | None] = relationship(
        back_populates="feature_vectors",
        foreign_keys=[observation_id],
    )
    event: Mapped[CandidateEvent | None] = relationship(
        back_populates="feature_vectors",
        foreign_keys=[event_id],
    )

    __table_args__ = (
        # ForeignKeys defined via explicit ForeignKeyConstraint so the model
        # file stays self-contained; SQLAlchemy resolves by column name.
        {"comment": "Extracted feature vectors linked to observations or events"},
    )


# ---------------------------------------------------------------------------
# 3. CandidateEvent
# ---------------------------------------------------------------------------

class CandidateEvent(Base):
    __tablename__ = "candidate_events"

    event_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    event_type_candidate: Mapped[str] = mapped_column(VARCHAR(255), nullable=False)
    alert_tier: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("'routine'"),
        index=True,
    )
    time_window_start: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        index=True,
    )
    time_window_end: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
    )
    location_estimate = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=True),
        nullable=True,
    )
    location_radius_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    domain_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    supporting_observations: Mapped[list[str] | None] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)),
        nullable=True,
    )
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    model_version: Mapped[str] = mapped_column(VARCHAR(100), nullable=False)
    explanation_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    explanation_detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        server_default=text("'tentative'"),
        index=True,
    )
    operator_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )

    # relationships
    feature_vectors: Mapped[list[FeatureVector]] = relationship(
        back_populates="event",
        foreign_keys=[FeatureVector.event_id],
    )

    __table_args__ = (
        CheckConstraint(
            "confidence_score >= 0.0 AND confidence_score <= 1.0",
            name="ck_candidate_event_confidence_range",
        ),
        CheckConstraint(
            "alert_tier IN ('flash', 'priority', 'routine')",
            name="ck_candidate_event_alert_tier",
        ),
        CheckConstraint(
            "status IN ('tentative', 'under_review', 'reviewed', 'dismissed', 'confirmed_historical_match', 'escalated')",
            name="ck_candidate_event_status",
        ),
    )


# ---------------------------------------------------------------------------
# 3b. AuditTrail — operator action log for candidate events
# ---------------------------------------------------------------------------

class AuditTrail(Base):
    __tablename__ = "audit_trail"

    audit_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    event_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=False,
        index=True,
    )
    action: Mapped[str] = mapped_column(VARCHAR(50), nullable=False)
    operator_id: Mapped[str] = mapped_column(VARCHAR(100), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )
    previous_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    new_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", JSONB, nullable=True,
    )

    __table_args__ = (
        Index("ix_audit_trail_event_timestamp", "event_id", "timestamp"),
    )


# ---------------------------------------------------------------------------
# 4. HistoricalReferenceEvent
# ---------------------------------------------------------------------------

class HistoricalReferenceEvent(Base):
    __tablename__ = "historical_reference_events"

    reference_event_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    event_label: Mapped[str] = mapped_column(VARCHAR(500), nullable=False)
    datetime_: Mapped[datetime] = mapped_column(
        "datetime",
        TIMESTAMP(timezone=True),
        nullable=False,
        index=True,
    )
    location = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=True),
        nullable=True,
    )
    event_class: Mapped[str] = mapped_column(VARCHAR(100), nullable=False, index=True)
    target_class: Mapped[str | None] = mapped_column(VARCHAR(100), nullable=True)
    weapon_class: Mapped[str | None] = mapped_column(VARCHAR(100), nullable=True)
    source_provenance: Mapped[str] = mapped_column(VARCHAR(255), nullable=False)
    certainty_grade: Mapped[str] = mapped_column(String(20), nullable=False)
    iss_geometry: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    metadata_: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", JSONB, nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "event_class IN ('missile_launch', 'missile_impact', 'airstrike', "
            "'artillery', 'drone', 'explosion', 'fire', 'other')",
            name="ck_hist_ref_event_class",
        ),
        CheckConstraint(
            "target_class IS NULL OR target_class IN "
            "('military', 'civilian_infra', 'dual_use', 'unknown')",
            name="ck_hist_ref_target_class",
        ),
        CheckConstraint(
            "weapon_class IS NULL OR weapon_class IN "
            "('ballistic', 'cruise', 'hypersonic', 'rocket', "
            "'artillery_shell', 'uav', 'unknown')",
            name="ck_hist_ref_weapon_class",
        ),
        CheckConstraint(
            "certainty_grade IN ('confirmed', 'probable', 'reported', 'unverified')",
            name="ck_hist_ref_certainty_grade",
        ),
    )


# ---------------------------------------------------------------------------
# 5. SensorNode
# ---------------------------------------------------------------------------

class SensorNode(Base):
    __tablename__ = "sensor_nodes"

    node_id: Mapped[str] = mapped_column(VARCHAR(100), primary_key=True)
    device_type: Mapped[str] = mapped_column(VARCHAR(50), nullable=False)
    hostname: Mapped[str] = mapped_column(VARCHAR(255), nullable=False)
    role: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    health_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("'offline'"),
    )
    last_heartbeat: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=True,
    )
    software_version: Mapped[str | None] = mapped_column(VARCHAR(100), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "health_status IN ('online', 'degraded', 'offline')",
            name="ck_sensor_node_health_status",
        ),
    )


# ---------------------------------------------------------------------------
# 6. SweepRecord
# ---------------------------------------------------------------------------

class SweepRecord(Base):
    __tablename__ = "sweep_records"

    sweep_id: Mapped[str] = mapped_column(VARCHAR(255), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=True,
    )
    sources_queried: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    sources_succeeded: Mapped[list[str] | None] = mapped_column(ARRAY(String), nullable=True)
    sources_failed: Mapped[list[str] | None] = mapped_column(ARRAY(String), nullable=True)
    observation_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("0"),
    )
    metadata_: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", JSONB, nullable=True
    )


# ---------------------------------------------------------------------------
# 7. ApiKey — API key authentication
# ---------------------------------------------------------------------------

class ApiKey(Base):
    __tablename__ = "api_keys"

    key_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    key_hash: Mapped[str] = mapped_column(
        VARCHAR(64), nullable=False, unique=True, index=True,
    )
    key_prefix: Mapped[str] = mapped_column(
        VARCHAR(8), nullable=False, server_default=text("''"),
    )
    user_name: Mapped[str] = mapped_column(VARCHAR(100), nullable=False)
    role: Mapped[str] = mapped_column(
        VARCHAR(20), nullable=False, server_default=text("'viewer'"),
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    revoked: Mapped[bool] = mapped_column(
        nullable=False, server_default=text("FALSE"),
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True,
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True,
    )
    created_by: Mapped[str | None] = mapped_column(
        VARCHAR(100), nullable=True,
    )


# ---------------------------------------------------------------------------
# Add deferred foreign keys for FeatureVector
# ---------------------------------------------------------------------------
from sqlalchemy import ForeignKeyConstraint  # noqa: E402

FeatureVector.__table__.append_constraint(
    ForeignKeyConstraint(
        ["observation_id"],
        ["observations.observation_id"],
        name="fk_feature_vector_observation",
        ondelete="SET NULL",
    )
)
FeatureVector.__table__.append_constraint(
    ForeignKeyConstraint(
        ["event_id"],
        ["candidate_events.event_id"],
        name="fk_feature_vector_event",
        ondelete="SET NULL",
    )
)
