"""Materialized views for dashboard aggregations.

Pre-compute expensive aggregations that would otherwise require full table scans.
Refreshed after each sweep cycle via refresh_materialized_views().

Revision ID: 004_materialized_views
Revises: 003_performance_indexes
Create Date: 2026-04-15
"""
from typing import Sequence, Union

from alembic import op

# revision identifiers
revision: str = "004_materialized_views"
down_revision: Union[str, None] = "003_performance_indexes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ================================================================
    # 1. Observation counts by source type and hour
    # Used by: timeline density chart, sweep delta panel, source health
    # ================================================================
    op.execute("""
        CREATE MATERIALIZED VIEW IF NOT EXISTS mv_obs_hourly_counts AS
        SELECT
            source_type,
            date_trunc('hour', timestamp_start) AS hour,
            count(*) AS observation_count,
            avg(confidence_raw) AS avg_confidence,
            min(timestamp_start) AS first_seen,
            max(timestamp_start) AS last_seen
        FROM observations
        WHERE timestamp_start > (NOW() - INTERVAL '30 days')
        GROUP BY source_type, date_trunc('hour', timestamp_start)
        ORDER BY hour DESC, source_type
    """)

    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_hourly_counts
        ON mv_obs_hourly_counts (source_type, hour)
    """)

    # ================================================================
    # 2. Event summary by tier, status, and day
    # Used by: evaluation dashboard, alert trend charts
    # ================================================================
    op.execute("""
        CREATE MATERIALIZED VIEW IF NOT EXISTS mv_events_daily_summary AS
        SELECT
            alert_tier,
            status,
            date_trunc('day', created_at) AS day,
            count(*) AS event_count,
            avg(confidence_score) AS avg_confidence,
            avg(source_count) AS avg_source_count,
            avg(domain_count) AS avg_domain_count
        FROM candidate_events
        GROUP BY alert_tier, status, date_trunc('day', created_at)
        ORDER BY day DESC
    """)

    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_events_daily
        ON mv_events_daily_summary (alert_tier, status, day)
    """)

    # ================================================================
    # 3. Regional activity heatmap (1-degree grid cells)
    # Used by: map heatmap layer, regional delta computation
    # ================================================================
    op.execute("""
        CREATE MATERIALIZED VIEW IF NOT EXISTS mv_regional_activity AS
        SELECT
            round(lat::numeric, 0) AS grid_lat,
            round(lon::numeric, 0) AS grid_lon,
            source_type,
            count(*) AS observation_count,
            max(confidence_raw) AS max_confidence,
            max(timestamp_start) AS latest_observation
        FROM observations
        WHERE lat IS NOT NULL AND lon IS NOT NULL
            AND timestamp_start > (NOW() - INTERVAL '7 days')
        GROUP BY round(lat::numeric, 0), round(lon::numeric, 0), source_type
    """)

    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_mv_regional
        ON mv_regional_activity (grid_lat, grid_lon)
    """)

    # ================================================================
    # 4. Source health summary
    # Used by: node health panel, source status indicators, smoke tests
    # ================================================================
    op.execute("""
        CREATE MATERIALIZED VIEW IF NOT EXISTS mv_source_health AS
        SELECT
            source_type,
            count(*) AS total_observations,
            count(*) FILTER (WHERE timestamp_start > NOW() - INTERVAL '1 hour') AS last_hour_count,
            count(*) FILTER (WHERE timestamp_start > NOW() - INTERVAL '24 hours') AS last_day_count,
            max(timestamp_start) AS last_observation_at,
            avg(confidence_raw) AS avg_confidence,
            count(DISTINCT sweep_id) FILTER (WHERE sweep_id IS NOT NULL) AS sweep_count
        FROM observations
        WHERE timestamp_start > (NOW() - INTERVAL '7 days')
        GROUP BY source_type
    """)

    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_source_health
        ON mv_source_health (source_type)
    """)

    # ================================================================
    # 5. Sweep performance summary
    # Used by: sweep history page, delta panel, performance monitoring
    # ================================================================
    op.execute("""
        CREATE MATERIALIZED VIEW IF NOT EXISTS mv_sweep_summary AS
        SELECT
            s.sweep_id,
            s.started_at,
            s.completed_at,
            s.observation_count,
            array_length(s.sources_succeeded, 1) AS sources_ok,
            array_length(s.sources_failed, 1) AS sources_fail,
            EXTRACT(EPOCH FROM (s.completed_at - s.started_at)) AS duration_seconds,
            (SELECT count(*) FROM candidate_events ce
             WHERE ce.created_at BETWEEN s.started_at AND COALESCE(s.completed_at, NOW())
            ) AS events_generated
        FROM sweep_records s
        WHERE s.started_at > (NOW() - INTERVAL '7 days')
        ORDER BY s.started_at DESC
    """)

    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_sweep_summary
        ON mv_sweep_summary (sweep_id)
    """)

    # ================================================================
    # Refresh function — call after each sweep completes
    # Uses CONCURRENTLY so reads are not blocked during refresh
    # ================================================================
    op.execute("""
        CREATE OR REPLACE FUNCTION refresh_materialized_views()
        RETURNS void AS $$
        BEGIN
            REFRESH MATERIALIZED VIEW CONCURRENTLY mv_obs_hourly_counts;
            REFRESH MATERIALIZED VIEW CONCURRENTLY mv_events_daily_summary;
            REFRESH MATERIALIZED VIEW CONCURRENTLY mv_regional_activity;
            REFRESH MATERIALIZED VIEW CONCURRENTLY mv_source_health;
            REFRESH MATERIALIZED VIEW CONCURRENTLY mv_sweep_summary;
        END;
        $$ LANGUAGE plpgsql
    """)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS refresh_materialized_views()")
    op.execute("DROP MATERIALIZED VIEW IF EXISTS mv_sweep_summary")
    op.execute("DROP MATERIALIZED VIEW IF EXISTS mv_source_health")
    op.execute("DROP MATERIALIZED VIEW IF EXISTS mv_regional_activity")
    op.execute("DROP MATERIALIZED VIEW IF EXISTS mv_events_daily_summary")
    op.execute("DROP MATERIALIZED VIEW IF EXISTS mv_obs_hourly_counts")
