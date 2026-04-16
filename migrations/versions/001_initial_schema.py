"""Initial schema — full v2 blueprint data contract.

Revision ID: 001_initial
Revises: None
Create Date: 2026-04-14
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID, TIMESTAMP

# revision identifiers, used by Alembic.
revision: str = "001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# ---------------------------------------------------------------------------
# ENUM value lists — single source of truth
# ---------------------------------------------------------------------------

SOURCE_TYPES = (
    "rf_flipper", "wifi_csi", "historical_conflict", "iss_ephemeris",
    "sdr_hackrf", "sdr_kraken", "api_acled", "api_gdelt", "api_firms",
    "api_adsb", "api_ais", "api_gps_jamming", "api_radiation", "api_noaa",
    "api_external",
)

ALERT_TIERS = ("flash", "priority", "routine")

EVENT_STATUSES = ("tentative", "reviewed", "dismissed", "confirmed_historical_match")

CERTAINTY_GRADES = ("confirmed", "probable", "reported", "unverified")

HEALTH_STATUSES = ("online", "degraded", "offline")

EVENT_CLASSES = (
    "missile_launch", "missile_impact", "airstrike", "artillery",
    "drone", "explosion", "fire", "other",
)

TARGET_CLASSES = ("military", "civilian_infra", "dual_use", "unknown")

WEAPON_CLASSES = (
    "ballistic", "cruise", "hypersonic", "rocket",
    "artillery_shell", "uav", "unknown",
)


def upgrade() -> None:
    # ------------------------------------------------------------------
    # Extensions
    # ------------------------------------------------------------------
    op.execute('CREATE EXTENSION IF NOT EXISTS postgis')
    op.execute('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"')

    # ------------------------------------------------------------------
    # ENUM types
    # ------------------------------------------------------------------
    source_type_enum = sa.Enum(*SOURCE_TYPES, name="source_type_enum")
    alert_tier_enum = sa.Enum(*ALERT_TIERS, name="alert_tier_enum")
    event_status_enum = sa.Enum(*EVENT_STATUSES, name="event_status_enum")
    certainty_grade_enum = sa.Enum(*CERTAINTY_GRADES, name="certainty_grade_enum")
    health_status_enum = sa.Enum(*HEALTH_STATUSES, name="health_status_enum")

    source_type_enum.create(op.get_bind(), checkfirst=True)
    alert_tier_enum.create(op.get_bind(), checkfirst=True)
    event_status_enum.create(op.get_bind(), checkfirst=True)
    certainty_grade_enum.create(op.get_bind(), checkfirst=True)
    health_status_enum.create(op.get_bind(), checkfirst=True)

    # ------------------------------------------------------------------
    # 1. observations
    # ------------------------------------------------------------------
    op.create_table(
        "observations",
        sa.Column("observation_id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("source_type", source_type_enum, nullable=False),
        sa.Column("source_name", sa.VARCHAR(255), nullable=False),
        sa.Column("timestamp_start", TIMESTAMP(timezone=True), nullable=False),
        sa.Column("timestamp_end", TIMESTAMP(timezone=True), nullable=True),
        sa.Column("lat", sa.Float, nullable=True),
        sa.Column("lon", sa.Float, nullable=True),
        sa.Column("altitude_m", sa.Float, nullable=True),
        sa.Column("geog", sa.Column("geog", sa.text("geometry(Point,4326)")),
                  nullable=True) if False else None,  # handled by raw SQL below
        sa.Column("raw_payload_ref", sa.VARCHAR(1024), nullable=True),
        sa.Column("signal_summary", JSONB, nullable=True),
        sa.Column("confidence_raw", sa.Float, nullable=True),
        sa.Column("metadata", JSONB, nullable=True),
        sa.Column("sweep_id", sa.VARCHAR(255), nullable=True),
        sa.Column("ingested_at", TIMESTAMP(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.CheckConstraint(
            "confidence_raw IS NULL OR (confidence_raw >= 0.0 AND confidence_raw <= 1.0)",
            name="ck_observation_confidence_range",
        ),
    )

    # Add PostGIS geometry column
    op.execute(
        "SELECT AddGeometryColumn('observations', 'geog', 4326, 'POINT', 2)"
    )
    op.create_index("ix_observation_source_type", "observations", ["source_type"])
    op.create_index("ix_observation_timestamp_start", "observations", ["timestamp_start"])
    op.create_index("ix_observation_sweep_id", "observations", ["sweep_id"])
    op.create_index(
        "ix_observation_source_timestamp",
        "observations",
        ["source_type", "timestamp_start"],
    )
    op.execute(
        "CREATE INDEX ix_observation_geog_gist ON observations USING GIST (geog)"
    )

    # ------------------------------------------------------------------
    # 2. candidate_events
    # ------------------------------------------------------------------
    op.create_table(
        "candidate_events",
        sa.Column("event_id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("event_type_candidate", sa.VARCHAR(255), nullable=False),
        sa.Column("alert_tier", alert_tier_enum, nullable=False,
                  server_default=sa.text("'routine'")),
        sa.Column("time_window_start", TIMESTAMP(timezone=True), nullable=False),
        sa.Column("time_window_end", TIMESTAMP(timezone=True), nullable=False),
        sa.Column("location_radius_m", sa.Float, nullable=True),
        sa.Column("source_count", sa.Integer, nullable=False,
                  server_default=sa.text("1")),
        sa.Column("domain_count", sa.Integer, nullable=False,
                  server_default=sa.text("1")),
        sa.Column("supporting_observations", sa.ARRAY(UUID(as_uuid=True)),
                  nullable=True),
        sa.Column("confidence_score", sa.Float, nullable=False),
        sa.Column("model_version", sa.VARCHAR(100), nullable=False),
        sa.Column("explanation_summary", sa.Text, nullable=True),
        sa.Column("explanation_detail", JSONB, nullable=True),
        sa.Column("status", event_status_enum, nullable=False,
                  server_default=sa.text("'tentative'")),
        sa.Column("operator_notes", sa.Text, nullable=True),
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.CheckConstraint(
            "confidence_score >= 0.0 AND confidence_score <= 1.0",
            name="ck_candidate_event_confidence_range",
        ),
    )

    # PostGIS column for location_estimate
    op.execute(
        "SELECT AddGeometryColumn('candidate_events', 'location_estimate', 4326, 'POINT', 2)"
    )
    op.create_index("ix_candidate_event_alert_tier", "candidate_events", ["alert_tier"])
    op.create_index("ix_candidate_event_time_start", "candidate_events", ["time_window_start"])
    op.create_index("ix_candidate_event_status", "candidate_events", ["status"])
    op.execute(
        "CREATE INDEX ix_candidate_event_location_gist "
        "ON candidate_events USING GIST (location_estimate)"
    )

    # ------------------------------------------------------------------
    # 3. feature_vectors
    # ------------------------------------------------------------------
    op.create_table(
        "feature_vectors",
        sa.Column("feature_id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("observation_id", UUID(as_uuid=True), nullable=True),
        sa.Column("event_id", UUID(as_uuid=True), nullable=True),
        sa.Column("feature_family", sa.VARCHAR(100), nullable=False),
        sa.Column("vector", sa.ARRAY(sa.Float), nullable=True),
        sa.Column("structured_values", JSONB, nullable=True),
        sa.Column("extraction_method", sa.VARCHAR(255), nullable=False),
        sa.Column("extracted_at", TIMESTAMP(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(
            ["observation_id"], ["observations.observation_id"],
            name="fk_feature_vector_observation",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["event_id"], ["candidate_events.event_id"],
            name="fk_feature_vector_event",
            ondelete="SET NULL",
        ),
    )
    op.create_index("ix_feature_vector_observation_id", "feature_vectors", ["observation_id"])
    op.create_index("ix_feature_vector_event_id", "feature_vectors", ["event_id"])

    # ------------------------------------------------------------------
    # 4. historical_reference_events
    # ------------------------------------------------------------------
    op.create_table(
        "historical_reference_events",
        sa.Column("reference_event_id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("event_label", sa.VARCHAR(500), nullable=False),
        sa.Column("datetime", TIMESTAMP(timezone=True), nullable=False),
        sa.Column("event_class", sa.VARCHAR(100), nullable=False),
        sa.Column("target_class", sa.VARCHAR(100), nullable=True),
        sa.Column("weapon_class", sa.VARCHAR(100), nullable=True),
        sa.Column("source_provenance", sa.VARCHAR(255), nullable=False),
        sa.Column("certainty_grade", certainty_grade_enum, nullable=False),
        sa.Column("iss_geometry", JSONB, nullable=True),
        sa.Column("metadata", JSONB, nullable=True),
        sa.CheckConstraint(
            "event_class IN ('missile_launch', 'missile_impact', 'airstrike', "
            "'artillery', 'drone', 'explosion', 'fire', 'other')",
            name="ck_hist_ref_event_class",
        ),
        sa.CheckConstraint(
            "target_class IS NULL OR target_class IN "
            "('military', 'civilian_infra', 'dual_use', 'unknown')",
            name="ck_hist_ref_target_class",
        ),
        sa.CheckConstraint(
            "weapon_class IS NULL OR weapon_class IN "
            "('ballistic', 'cruise', 'hypersonic', 'rocket', "
            "'artillery_shell', 'uav', 'unknown')",
            name="ck_hist_ref_weapon_class",
        ),
    )

    # PostGIS column for location
    op.execute(
        "SELECT AddGeometryColumn('historical_reference_events', 'location', 4326, 'POINT', 2)"
    )
    op.create_index("ix_hist_ref_datetime", "historical_reference_events", ["datetime"])
    op.create_index("ix_hist_ref_event_class", "historical_reference_events", ["event_class"])
    op.execute(
        "CREATE INDEX ix_hist_ref_location_gist "
        "ON historical_reference_events USING GIST (location)"
    )

    # ------------------------------------------------------------------
    # 5. sensor_nodes
    # ------------------------------------------------------------------
    op.create_table(
        "sensor_nodes",
        sa.Column("node_id", sa.VARCHAR(100), primary_key=True),
        sa.Column("device_type", sa.VARCHAR(50), nullable=False),
        sa.Column("hostname", sa.VARCHAR(255), nullable=False),
        sa.Column("role", sa.ARRAY(sa.String), nullable=False),
        sa.Column("health_status", health_status_enum, nullable=False,
                  server_default=sa.text("'offline'")),
        sa.Column("last_heartbeat", TIMESTAMP(timezone=True), nullable=True),
        sa.Column("software_version", sa.VARCHAR(100), nullable=True),
    )

    # ------------------------------------------------------------------
    # 6. sweep_records
    # ------------------------------------------------------------------
    op.create_table(
        "sweep_records",
        sa.Column("sweep_id", sa.VARCHAR(255), primary_key=True),
        sa.Column("started_at", TIMESTAMP(timezone=True), nullable=False),
        sa.Column("completed_at", TIMESTAMP(timezone=True), nullable=True),
        sa.Column("sources_queried", sa.ARRAY(sa.String), nullable=False),
        sa.Column("sources_succeeded", sa.ARRAY(sa.String), nullable=True),
        sa.Column("sources_failed", sa.ARRAY(sa.String), nullable=True),
        sa.Column("observation_count", sa.Integer, nullable=False,
                  server_default=sa.text("0")),
        sa.Column("metadata", JSONB, nullable=True),
    )


def downgrade() -> None:
    # Drop tables in reverse dependency order
    op.drop_table("sweep_records")
    op.drop_table("sensor_nodes")
    op.drop_table("feature_vectors")
    op.drop_table("historical_reference_events")
    op.drop_table("candidate_events")
    op.drop_table("observations")

    # Drop ENUM types
    op.execute("DROP TYPE IF EXISTS health_status_enum")
    op.execute("DROP TYPE IF EXISTS certainty_grade_enum")
    op.execute("DROP TYPE IF EXISTS event_status_enum")
    op.execute("DROP TYPE IF EXISTS alert_tier_enum")
    op.execute("DROP TYPE IF EXISTS source_type_enum")

    # Extensions are left in place (shared across databases)
