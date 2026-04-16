"""Performance indexes for common query patterns.

Every index here corresponds to an actual query executed by the API or analytics
pipeline. No speculative indexes — each one has a measured query it accelerates.

Revision ID: 003_performance_indexes
Revises: 002_audit_trail
Create Date: 2026-04-15
"""
from typing import Sequence, Union

from alembic import op

# revision identifiers
revision: str = "003_performance_indexes"
down_revision: Union[str, None] = "002_audit_trail"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ================================================================
    # OBSERVATIONS TABLE — the hottest table, millions of rows
    # ================================================================

    # Primary query pattern: filter by source_type + time range
    # Used by: sweep runner, API list_observations, GeoJSON /observations
    # INCLUDE columns create a covering index — avoids heap lookup for GeoJSON queries
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_obs_source_time_covering
        ON observations (source_type, timestamp_start DESC)
        INCLUDE (lat, lon, confidence_raw, signal_summary, sweep_id)
    """)

    # Time range queries without source filter
    # Used by: timeline view, replay mode, time-based API queries
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_obs_timestamp_desc
        ON observations (timestamp_start DESC)
    """)

    # Spatial queries: bounding box filter for map viewport
    # Used by: GeoJSON /observations with bbox param, spatial proximity rules
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_obs_spatial
        ON observations USING gist (
            ST_MakePoint(lon, lat)
        )
        WHERE lat IS NOT NULL AND lon IS NOT NULL
    """)

    # Sweep-based queries
    # Used by: delta computation, sweep results, per-sweep observation listing
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_obs_sweep
        ON observations (sweep_id, source_type)
        WHERE sweep_id IS NOT NULL
    """)

    # Recent observations — partial index for live feed
    # Used by: dashboard live feed, Redis consumer recent query
    # Much smaller than full index — only covers last 24h of data
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_obs_recent
        ON observations (timestamp_start DESC)
        WHERE timestamp_start > (NOW() - INTERVAL '24 hours')
    """)

    # Ingestion timestamp for cleanup/archival queries
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_obs_ingested
        ON observations (ingested_at DESC)
    """)

    # ================================================================
    # CANDIDATE_EVENTS TABLE
    # ================================================================

    # Primary query: alert feed — filter by tier + status + time
    # Used by: API list_events, alert feed, review queue
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_events_tier_status_time
        ON candidate_events (alert_tier, status, time_window_start DESC)
    """)

    # Confidence-based filtering (excludes dismissed events)
    # Used by: GeoJSON /events with confidence_min, ML evaluation
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_events_confidence
        ON candidate_events (confidence_score DESC)
        WHERE status != 'dismissed'
    """)

    # Spatial queries for map GeoJSON
    # Used by: GeoJSON /events endpoint
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_events_spatial
        ON candidate_events USING gist (location_estimate)
        WHERE location_estimate IS NOT NULL
    """)

    # Review queue: tentative + under_review events, FLASH first
    # Used by: workflow /queue endpoint, ReviewQueue component
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_events_review_queue
        ON candidate_events (alert_tier, created_at ASC)
        WHERE status IN ('tentative', 'under_review')
    """)

    # Model version tracking
    # Used by: evaluation queries, model performance comparison
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_events_model_version
        ON candidate_events (model_version, created_at DESC)
    """)

    # ================================================================
    # HISTORICAL_REFERENCE_EVENTS TABLE
    # ================================================================

    # Time + class filtering
    # Used by: evaluation replay, API list_historical, case study analysis
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_hist_time_class
        ON historical_reference_events (datetime_ DESC, event_class)
    """)

    # Spatial queries
    # Used by: GeoJSON /historical, evaluation spatial matching
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_hist_spatial
        ON historical_reference_events USING gist (location)
        WHERE location IS NOT NULL
    """)

    # Events needing ISS geometry computation
    # Used by: compute_iss_geometry.py script (bulk processing)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_hist_no_geometry
        ON historical_reference_events (reference_event_id)
        WHERE iss_geometry IS NULL OR iss_geometry = '{}'::jsonb
    """)

    # Source provenance filtering
    # Used by: API filter by provenance, import deduplication
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_hist_provenance
        ON historical_reference_events (source_provenance)
    """)

    # ================================================================
    # FEATURE_VECTORS TABLE
    # ================================================================

    # Lookup by observation
    # Used by: scorer batch processing, feature retrieval
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_fv_observation
        ON feature_vectors (observation_id)
        WHERE observation_id IS NOT NULL
    """)

    # Lookup by event
    # Used by: evidence panel feature display
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_fv_event
        ON feature_vectors (event_id)
        WHERE event_id IS NOT NULL
    """)

    # Feature family + time for model training queries
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_fv_family
        ON feature_vectors (feature_family, extracted_at DESC)
    """)

    # ================================================================
    # SWEEP_RECORDS TABLE
    # ================================================================

    # Time-ordered sweep listing
    # Used by: API list_sweeps, delta computation, health check
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_sweep_time
        ON sweep_records (started_at DESC)
    """)

    # ================================================================
    # SENSOR_NODES TABLE
    # ================================================================

    # Health status filtering
    # Used by: cluster monitor, health endpoint, node health panel
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_nodes_health
        ON sensor_nodes (health_status, last_heartbeat DESC)
    """)

    # ================================================================
    # AUDIT_TRAIL TABLE
    # ================================================================

    # Event audit trail (chronological)
    # Used by: workflow /audit endpoint, evidence panel audit log
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_audit_event_time
        ON audit_trail (event_id, timestamp DESC)
    """)

    # Operator activity queries
    # Used by: workflow /stats endpoint
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_audit_operator_time
        ON audit_trail (operator_id, timestamp DESC)
    """)

    # ================================================================
    # FULL-TEXT SEARCH INDEXES (for global search endpoint)
    # ================================================================

    # Event text search
    # Used by: GET /api/v1/search/?q=... for candidate events
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_events_search
        ON candidate_events USING gin (
            to_tsvector('english',
                COALESCE(event_type_candidate, '') || ' ' ||
                COALESCE(explanation_summary, '')
            )
        )
    """)

    # Historical event text search
    # Used by: GET /api/v1/search/?q=... for historical events
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_hist_search
        ON historical_reference_events USING gin (
            to_tsvector('english',
                COALESCE(event_label, '') || ' ' ||
                COALESCE(event_class, '') || ' ' ||
                COALESCE(weapon_class, '') || ' ' ||
                COALESCE(target_class, '')
            )
        )
    """)

    # ================================================================
    # UPDATE STATISTICS for the query planner
    # ================================================================
    op.execute("ANALYZE observations")
    op.execute("ANALYZE candidate_events")
    op.execute("ANALYZE historical_reference_events")
    op.execute("ANALYZE feature_vectors")
    op.execute("ANALYZE audit_trail")
    op.execute("ANALYZE sensor_nodes")


def downgrade() -> None:
    indexes = [
        # Observations
        "idx_obs_source_time_covering",
        "idx_obs_timestamp_desc",
        "idx_obs_spatial",
        "idx_obs_sweep",
        "idx_obs_recent",
        "idx_obs_ingested",
        # Candidate events
        "idx_events_tier_status_time",
        "idx_events_confidence",
        "idx_events_spatial",
        "idx_events_review_queue",
        "idx_events_model_version",
        "idx_events_search",
        # Historical events
        "idx_hist_time_class",
        "idx_hist_spatial",
        "idx_hist_no_geometry",
        "idx_hist_provenance",
        "idx_hist_search",
        # Feature vectors
        "idx_fv_observation",
        "idx_fv_event",
        "idx_fv_family",
        # Sweep records
        "idx_sweep_time",
        # Sensor nodes
        "idx_nodes_health",
        # Audit trail
        "idx_audit_event_time",
        "idx_audit_operator_time",
    ]

    for idx in indexes:
        op.execute(f"DROP INDEX IF EXISTS {idx}")
