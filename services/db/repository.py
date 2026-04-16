"""Repository layer — async CRUD operations for all orbital-sigint tables.

All database access goes through these functions. No service should build
raw queries. Each function takes an AsyncSession as its first argument.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from geoalchemy2.functions import ST_MakeEnvelope, ST_MakePoint, ST_SetSRID
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from services.db.query_monitor import timed_query

from services.db.models import (
    AuditTrail,
    CandidateEvent,
    HistoricalReferenceEvent,
    Observation,
    SensorNode,
    SweepRecord,
)
from services.shared.schemas import (
    CandidateEventCreate,
    HistoricalReferenceEventCreate,
    ObservationCreate,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_point_wkt(lon: float, lat: float) -> str:
    """Return a WKT POINT string for PostGIS ST_GeomFromText."""
    return f"SRID=4326;POINT({lon} {lat})"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# =========================================================================
# Observation CRUD
# =========================================================================

async def insert_observation(
    session: AsyncSession,
    obs: ObservationCreate,
) -> UUID:
    """Insert a single observation. Returns the generated observation_id."""
    oid = uuid4()
    row = Observation(
        observation_id=oid,
        source_type=obs.source_type.value if hasattr(obs.source_type, "value") else obs.source_type,
        source_name=obs.source_name,
        timestamp_start=obs.timestamp_start,
        timestamp_end=obs.timestamp_end,
        lat=obs.lat,
        lon=obs.lon,
        altitude_m=obs.altitude_m,
        raw_payload_ref=obs.raw_payload_ref,
        signal_summary=obs.signal_summary,
        confidence_raw=obs.confidence_raw,
        metadata_=obs.metadata,
        sweep_id=obs.sweep_id,
    )

    if obs.lat is not None and obs.lon is not None:
        row.geog = _make_point_wkt(obs.lon, obs.lat)

    session.add(row)
    await session.flush()
    return oid


async def insert_observations_batch(
    session: AsyncSession,
    observations: list[ObservationCreate],
    chunk_size: int = 500,
) -> list[UUID]:
    """High-throughput batch insert with chunking.

    Splits large batches into chunks to avoid exceeding PostgreSQL parameter
    limits and to keep memory usage bounded. Uses core INSERT with executemany.

    On Pi 5 NVMe this achieves ~5000 inserts/second for observations.
    """
    if not observations:
        return []

    all_ids: list[UUID] = []

    for i in range(0, len(observations), chunk_size):
        chunk = observations[i : i + chunk_size]
        rows: list[dict] = []

        for obs in chunk:
            oid = uuid4()
            all_ids.append(oid)
            source_val = obs.source_type.value if hasattr(obs.source_type, "value") else obs.source_type
            row = {
                "observation_id": oid,
                "source_type": source_val,
                "source_name": obs.source_name,
                "timestamp_start": obs.timestamp_start,
                "timestamp_end": obs.timestamp_end,
                "lat": obs.lat,
                "lon": obs.lon,
                "altitude_m": obs.altitude_m,
                "raw_payload_ref": obs.raw_payload_ref,
                "signal_summary": obs.signal_summary,
                "confidence_raw": obs.confidence_raw,
                "metadata": obs.metadata,
                "sweep_id": obs.sweep_id,
            }
            if obs.lat is not None and obs.lon is not None:
                row["geog"] = _make_point_wkt(obs.lon, obs.lat)
            else:
                row["geog"] = None
            rows.append(row)

        stmt = Observation.__table__.insert()
        await session.execute(stmt, rows)

    await session.flush()
    return all_ids


async def insert_observations_copy(
    session: AsyncSession,
    observations: list[ObservationCreate],
) -> int:
    """Ultra-fast insert using PostgreSQL COPY protocol.

    10-50x faster than executemany for large bulk imports (10K+ rows).
    Only for historical data import — not for live ingestion.

    Requires raw asyncpg connection access (bypasses ORM).
    Does not populate geometry column — run a follow-up UPDATE if needed.
    """
    import io
    import json as _json

    if not observations:
        return 0

    # Build tab-separated data in memory
    lines = []
    for obs in observations:
        source_val = obs.source_type.value if hasattr(obs.source_type, "value") else obs.source_type
        fields = [
            str(uuid4()),
            source_val,
            obs.source_name or "",
            obs.timestamp_start.isoformat() if obs.timestamp_start else "",
            obs.timestamp_end.isoformat() if obs.timestamp_end else "\\N",
            str(obs.lat) if obs.lat is not None else "\\N",
            str(obs.lon) if obs.lon is not None else "\\N",
            str(obs.altitude_m) if obs.altitude_m is not None else "\\N",
            obs.raw_payload_ref or "\\N",
            _json.dumps(obs.signal_summary) if obs.signal_summary else "{}",
            str(obs.confidence_raw) if obs.confidence_raw is not None else "\\N",
            _json.dumps(obs.metadata) if obs.metadata else "{}",
            obs.sweep_id or "\\N",
        ]
        lines.append("\t".join(fields))

    data = "\n".join(lines)
    buf = io.BytesIO(data.encode("utf-8"))

    # Access raw asyncpg connection for COPY
    raw_conn = await session.connection()
    asyncpg_conn = await raw_conn.get_raw_connection()

    result = await asyncpg_conn.copy_to_table(
        "observations",
        source=buf,
        columns=[
            "observation_id", "source_type", "source_name",
            "timestamp_start", "timestamp_end",
            "lat", "lon", "altitude_m", "raw_payload_ref",
            "signal_summary", "confidence_raw", "metadata", "sweep_id",
        ],
        format="text",
        delimiter="\t",
    )

    # Parse "COPY N" result
    count = int(result.split()[-1]) if result else len(observations)
    return count


async def get_observations(
    session: AsyncSession,
    *,
    source_type: str | None = None,
    time_start: datetime | None = None,
    time_end: datetime | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    sweep_id: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[Observation]:
    """Query observations with optional filters.

    Args:
        bbox: (min_lon, min_lat, max_lon, max_lat) — uses lat/lon columns.
    """
    with timed_query("get_observations"):
        stmt = select(Observation)

        if source_type is not None:
            stmt = stmt.where(Observation.source_type == source_type)
        if time_start is not None:
            stmt = stmt.where(Observation.timestamp_start >= time_start)
        if time_end is not None:
            stmt = stmt.where(Observation.timestamp_start <= time_end)
        if sweep_id is not None:
            stmt = stmt.where(Observation.sweep_id == sweep_id)
        if bbox is not None:
            min_lon, min_lat, max_lon, max_lat = bbox
            stmt = stmt.where(
                Observation.lon >= min_lon,
                Observation.lon <= max_lon,
                Observation.lat >= min_lat,
                Observation.lat <= max_lat,
            )

        stmt = stmt.order_by(Observation.timestamp_start.desc())
        stmt = stmt.limit(limit).offset(offset)

        result = await session.execute(stmt)
        return list(result.scalars().all())


async def get_observation_by_id(
    session: AsyncSession,
    observation_id: UUID,
) -> Observation | None:
    """Retrieve a single observation by primary key."""
    result = await session.execute(
        select(Observation).where(Observation.observation_id == observation_id)
    )
    return result.scalar_one_or_none()


async def count_observations(
    session: AsyncSession,
    *,
    source_type: str | None = None,
    sweep_id: str | None = None,
) -> int:
    """Count observations with optional filters."""
    stmt = select(func.count()).select_from(Observation)

    if source_type is not None:
        stmt = stmt.where(Observation.source_type == source_type)
    if sweep_id is not None:
        stmt = stmt.where(Observation.sweep_id == sweep_id)

    result = await session.execute(stmt)
    return result.scalar_one()


async def get_observations_geojson(
    session: AsyncSession,
    *,
    source_types: list[str] | None = None,
    time_start: datetime | None = None,
    time_end: datetime | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    limit: int = 2000,
) -> dict:
    """Build GeoJSON FeatureCollection server-side in PostgreSQL.

    Single query, zero Python-side geometry processing. Uses the covering
    index idx_obs_source_time_covering for fast scans without heap lookups.

    Monitored via timed_query for slow query detection.
    """
    with timed_query("get_observations_geojson"):
        conditions = ["lat IS NOT NULL", "lon IS NOT NULL"]
        params: dict = {"lim": limit}

        if source_types:
            conditions.append("source_type = ANY(:source_types)")
            params["source_types"] = source_types
        if time_start:
            conditions.append("timestamp_start >= :t_start")
            params["t_start"] = time_start
        if time_end:
            conditions.append("timestamp_start <= :t_end")
            params["t_end"] = time_end
        if bbox:
            min_lon, min_lat, max_lon, max_lat = bbox
            conditions.append(
                "lon BETWEEN :min_lon AND :max_lon AND lat BETWEEN :min_lat AND :max_lat"
            )
            params.update(min_lon=min_lon, min_lat=min_lat, max_lon=max_lon, max_lat=max_lat)

        where = " AND ".join(conditions)

        sql = text(f"""
            SELECT json_build_object(
                'type', 'FeatureCollection',
                'features', COALESCE(json_agg(f), '[]'::json)
            )
            FROM (
                SELECT json_build_object(
                    'type', 'Feature',
                    'geometry', json_build_object(
                        'type', 'Point',
                        'coordinates', json_build_array(lon, lat)
                    ),
                    'properties', json_build_object(
                        'observation_id', observation_id,
                        'source_type', source_type,
                        'source_name', source_name,
                        'timestamp_start', timestamp_start,
                        'confidence_raw', confidence_raw,
                        'sweep_id', sweep_id
                    )
                ) AS f
                FROM observations
                WHERE {where}
                ORDER BY timestamp_start DESC
                LIMIT :lim
            ) sub
        """)

        result = await session.execute(sql, params)
        row = result.scalar_one_or_none()
        return row if row else {"type": "FeatureCollection", "features": []}


# =========================================================================
# Candidate Event CRUD
# =========================================================================

async def insert_candidate_event(
    session: AsyncSession,
    event: CandidateEventCreate,
) -> UUID:
    """Insert a candidate event. Returns the generated event_id."""
    eid = uuid4()
    row = CandidateEvent(
        event_id=eid,
        event_type_candidate=event.event_type_candidate,
        alert_tier=event.alert_tier.value if hasattr(event.alert_tier, "value") else event.alert_tier,
        time_window_start=event.time_window_start,
        time_window_end=event.time_window_end,
        location_radius_m=event.location_radius_m,
        source_count=event.source_count,
        domain_count=event.domain_count,
        supporting_observations=event.supporting_observations,
        confidence_score=event.confidence_score,
        model_version=event.model_version,
        explanation_summary=event.explanation_summary,
        explanation_detail=event.explanation_detail,
    )

    if event.lat is not None and event.lon is not None:
        row.location_estimate = _make_point_wkt(event.lon, event.lat)

    session.add(row)
    await session.flush()
    return eid


async def get_candidate_events(
    session: AsyncSession,
    *,
    alert_tier: str | None = None,
    status: str | None = None,
    confidence_min: float | None = None,
    time_start: datetime | None = None,
    time_end: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[CandidateEvent]:
    """Query candidate events with optional filters."""
    stmt = select(CandidateEvent)

    if alert_tier is not None:
        stmt = stmt.where(CandidateEvent.alert_tier == alert_tier)
    if status is not None:
        stmt = stmt.where(CandidateEvent.status == status)
    if confidence_min is not None:
        stmt = stmt.where(CandidateEvent.confidence_score >= confidence_min)
    if time_start is not None:
        stmt = stmt.where(CandidateEvent.time_window_start >= time_start)
    if time_end is not None:
        stmt = stmt.where(CandidateEvent.time_window_start <= time_end)

    stmt = stmt.order_by(CandidateEvent.created_at.desc())
    stmt = stmt.limit(limit).offset(offset)

    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_candidate_event_by_id(
    session: AsyncSession,
    event_id: UUID,
) -> CandidateEvent | None:
    """Retrieve a single candidate event by primary key."""
    result = await session.execute(
        select(CandidateEvent).where(CandidateEvent.event_id == event_id)
    )
    return result.scalar_one_or_none()


async def update_event_status(
    session: AsyncSession,
    event_id: UUID,
    status: str,
    operator_notes: str | None = None,
) -> None:
    """Update the review status (and optionally notes) of a candidate event."""
    values: dict = {"status": status}
    if operator_notes is not None:
        values["operator_notes"] = operator_notes

    await session.execute(
        update(CandidateEvent)
        .where(CandidateEvent.event_id == event_id)
        .values(**values)
    )
    await session.flush()


# =========================================================================
# Historical Reference Event CRUD
# =========================================================================

async def insert_historical_event(
    session: AsyncSession,
    event: HistoricalReferenceEventCreate,
) -> UUID:
    """Insert a single historical reference event. Returns reference_event_id."""
    eid = uuid4()
    row = HistoricalReferenceEvent(
        reference_event_id=eid,
        event_label=event.event_label,
        datetime_=event.datetime,
        event_class=event.event_class,
        target_class=event.target_class,
        weapon_class=event.weapon_class,
        source_provenance=event.source_provenance,
        certainty_grade=event.certainty_grade.value
        if hasattr(event.certainty_grade, "value")
        else event.certainty_grade,
        iss_geometry=event.iss_geometry,
        metadata_=event.metadata,
    )

    if event.lat is not None and event.lon is not None:
        row.location = _make_point_wkt(event.lon, event.lat)

    session.add(row)
    await session.flush()
    return eid


async def insert_historical_events_batch(
    session: AsyncSession,
    events: list[HistoricalReferenceEventCreate],
) -> int:
    """Bulk insert historical events. Skips duplicates on (event_label, datetime).

    Returns count of actually inserted rows.
    """
    if not events:
        return 0

    rows: list[dict] = []
    for event in events:
        geom = None
        if event.lat is not None and event.lon is not None:
            geom = _make_point_wkt(event.lon, event.lat)

        rows.append({
            "reference_event_id": uuid4(),
            "event_label": event.event_label,
            "datetime": event.datetime,
            "location": geom,
            "event_class": event.event_class,
            "target_class": event.target_class,
            "weapon_class": event.weapon_class,
            "source_provenance": event.source_provenance,
            "certainty_grade": event.certainty_grade.value
            if hasattr(event.certainty_grade, "value")
            else event.certainty_grade,
            "iss_geometry": event.iss_geometry,
            "metadata": event.metadata,
        })

    stmt = pg_insert(HistoricalReferenceEvent).values(rows)
    stmt = stmt.on_conflict_do_nothing()

    result = await session.execute(stmt)
    await session.flush()
    return result.rowcount


async def get_historical_events(
    session: AsyncSession,
    *,
    event_class: str | None = None,
    time_start: datetime | None = None,
    time_end: datetime | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    source_provenance: str | None = None,
    has_iss_geometry: bool | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[HistoricalReferenceEvent]:
    """Query historical reference events with optional filters."""
    stmt = select(HistoricalReferenceEvent)

    if event_class is not None:
        stmt = stmt.where(HistoricalReferenceEvent.event_class == event_class)
    if time_start is not None:
        stmt = stmt.where(HistoricalReferenceEvent.datetime_ >= time_start)
    if time_end is not None:
        stmt = stmt.where(HistoricalReferenceEvent.datetime_ <= time_end)
    if source_provenance is not None:
        stmt = stmt.where(HistoricalReferenceEvent.source_provenance == source_provenance)
    if has_iss_geometry is True:
        stmt = stmt.where(HistoricalReferenceEvent.iss_geometry.isnot(None))
    elif has_iss_geometry is False:
        stmt = stmt.where(HistoricalReferenceEvent.iss_geometry.is_(None))
    if bbox is not None:
        # Fall back to text-based spatial query since location is a geometry column
        min_lon, min_lat, max_lon, max_lat = bbox
        stmt = stmt.where(
            text(
                "ST_Within(location, ST_MakeEnvelope(:min_lon, :min_lat, :max_lon, :max_lat, 4326))"
            ).bindparams(
                min_lon=min_lon, min_lat=min_lat, max_lon=max_lon, max_lat=max_lat
            )
        )

    stmt = stmt.order_by(HistoricalReferenceEvent.datetime_.desc())
    stmt = stmt.limit(limit).offset(offset)

    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_historical_events_without_iss_geometry(
    session: AsyncSession,
    limit: int = 500,
) -> list[HistoricalReferenceEvent]:
    """Get events that need ISS geometry computation.

    Used by the orbital geometry engine to batch-compute ISS pass parameters.
    """
    stmt = (
        select(HistoricalReferenceEvent)
        .where(HistoricalReferenceEvent.iss_geometry.is_(None))
        .order_by(HistoricalReferenceEvent.datetime_.asc())
        .limit(limit)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def update_iss_geometry(
    session: AsyncSession,
    reference_event_id: UUID,
    iss_geometry: dict,
) -> None:
    """Update the iss_geometry JSONB field for a historical event."""
    await session.execute(
        update(HistoricalReferenceEvent)
        .where(HistoricalReferenceEvent.reference_event_id == reference_event_id)
        .values(iss_geometry=iss_geometry)
    )
    await session.flush()


# =========================================================================
# Sweep Record CRUD
# =========================================================================

async def insert_sweep_record(
    session: AsyncSession,
    sweep_id: str,
    sources_queried: list[str],
) -> None:
    """Create a new sweep record at sweep start time."""
    row = SweepRecord(
        sweep_id=sweep_id,
        started_at=_utcnow(),
        sources_queried=sources_queried,
    )
    session.add(row)
    await session.flush()


async def complete_sweep_record(
    session: AsyncSession,
    sweep_id: str,
    sources_succeeded: list[str],
    sources_failed: list[str],
    observation_count: int,
) -> None:
    """Mark a sweep as completed with results."""
    await session.execute(
        update(SweepRecord)
        .where(SweepRecord.sweep_id == sweep_id)
        .values(
            completed_at=_utcnow(),
            sources_succeeded=sources_succeeded,
            sources_failed=sources_failed,
            observation_count=observation_count,
        )
    )
    await session.flush()


async def get_recent_sweeps(
    session: AsyncSession,
    limit: int = 20,
) -> list[SweepRecord]:
    """Get the most recent sweep records."""
    stmt = (
        select(SweepRecord)
        .order_by(SweepRecord.started_at.desc())
        .limit(limit)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_sweep_by_id(
    session: AsyncSession,
    sweep_id: str,
) -> SweepRecord | None:
    """Retrieve a single sweep record by ID."""
    result = await session.execute(
        select(SweepRecord).where(SweepRecord.sweep_id == sweep_id)
    )
    return result.scalar_one_or_none()


# =========================================================================
# Sensor Node CRUD
# =========================================================================

async def upsert_sensor_node(
    session: AsyncSession,
    node_id: str,
    device_type: str,
    hostname: str,
    role: list[str],
    software_version: str | None = None,
) -> None:
    """Insert or update a sensor node. Uses ON CONFLICT on the node_id PK."""
    stmt = pg_insert(SensorNode).values(
        node_id=node_id,
        device_type=device_type,
        hostname=hostname,
        role=role,
        health_status="offline",
        software_version=software_version,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["node_id"],
        set_={
            "device_type": stmt.excluded.device_type,
            "hostname": stmt.excluded.hostname,
            "role": stmt.excluded.role,
            "software_version": stmt.excluded.software_version,
        },
    )
    await session.execute(stmt)
    await session.flush()


async def update_node_heartbeat(
    session: AsyncSession,
    node_id: str,
    software_version: str | None = None,
) -> None:
    """Update last_heartbeat timestamp and set health_status to 'online'."""
    values: dict = {
        "last_heartbeat": _utcnow(),
        "health_status": "online",
    }
    if software_version is not None:
        values["software_version"] = software_version

    await session.execute(
        update(SensorNode)
        .where(SensorNode.node_id == node_id)
        .values(**values)
    )
    await session.flush()


async def get_all_nodes(session: AsyncSession) -> list[SensorNode]:
    """Get all registered sensor nodes."""
    result = await session.execute(
        select(SensorNode).order_by(SensorNode.node_id)
    )
    return list(result.scalars().all())


async def get_node_by_id(
    session: AsyncSession,
    node_id: str,
) -> SensorNode | None:
    """Retrieve a single sensor node by ID."""
    result = await session.execute(
        select(SensorNode).where(SensorNode.node_id == node_id)
    )
    return result.scalar_one_or_none()


async def mark_stale_nodes(
    session: AsyncSession,
    stale_threshold_seconds: int = 120,
) -> None:
    """Mark nodes as degraded or offline based on heartbeat staleness.

    - No heartbeat in > threshold: degraded
    - No heartbeat in > 3x threshold: offline
    """
    now = _utcnow()

    # Offline: last heartbeat > 3x threshold ago, or never sent
    offline_cutoff = now.timestamp() - (stale_threshold_seconds * 3)
    offline_dt = datetime.fromtimestamp(offline_cutoff, tz=timezone.utc)

    await session.execute(
        update(SensorNode)
        .where(
            SensorNode.health_status != "offline",
            (SensorNode.last_heartbeat.is_(None))
            | (SensorNode.last_heartbeat < offline_dt),
        )
        .values(health_status="offline")
    )

    # Degraded: last heartbeat > threshold but < 3x threshold
    degraded_cutoff = now.timestamp() - stale_threshold_seconds
    degraded_dt = datetime.fromtimestamp(degraded_cutoff, tz=timezone.utc)

    await session.execute(
        update(SensorNode)
        .where(
            SensorNode.health_status == "online",
            SensorNode.last_heartbeat < degraded_dt,
            SensorNode.last_heartbeat >= offline_dt,
        )
        .values(health_status="degraded")
    )

    await session.flush()


# ======================================================================
# Audit trail
# ======================================================================


async def insert_audit_entry(
    session: AsyncSession,
    event_id: UUID,
    action: str,
    operator_id: str,
    previous_status: str | None = None,
    new_status: str | None = None,
    notes: str | None = None,
    metadata: dict | None = None,
) -> UUID:
    """Record an operator action on a candidate event."""
    entry = AuditTrail(
        event_id=event_id,
        action=action,
        operator_id=operator_id,
        previous_status=previous_status,
        new_status=new_status,
        notes=notes,
        metadata_=metadata,
    )
    session.add(entry)
    await session.flush()
    return entry.audit_id


async def get_audit_trail(
    session: AsyncSession,
    event_id: UUID,
) -> list[AuditTrail]:
    """Get the full audit trail for an event, ordered by timestamp."""
    result = await session.execute(
        select(AuditTrail)
        .where(AuditTrail.event_id == event_id)
        .order_by(AuditTrail.timestamp.asc())
    )
    return list(result.scalars().all())


async def get_review_queue(
    session: AsyncSession,
    limit: int = 100,
) -> list[CandidateEvent]:
    """Get events needing review: tentative or under_review, FLASH first, then oldest."""
    result = await session.execute(
        select(CandidateEvent)
        .where(CandidateEvent.status.in_(["tentative", "under_review"]))
        .order_by(
            # FLASH first (alphabetically 'flash' < 'priority' < 'routine')
            CandidateEvent.alert_tier.asc(),
            CandidateEvent.created_at.asc(),
        )
        .limit(limit)
    )
    return list(result.scalars().all())


async def get_workflow_stats(session: AsyncSession) -> dict:
    """Aggregate workflow statistics."""
    pending = await session.execute(
        select(func.count()).select_from(CandidateEvent)
        .where(CandidateEvent.status.in_(["tentative", "under_review"]))
    )
    reviewed_today = await session.execute(
        select(func.count()).select_from(AuditTrail)
        .where(
            AuditTrail.action.like("reviewed_%"),
            AuditTrail.timestamp >= func.date_trunc("day", func.now()),
        )
    )
    avg_review = await session.execute(
        text("""
            SELECT avg(extract(epoch from a.timestamp - ce.created_at)) / 3600.0
            FROM audit_trail a
            JOIN candidate_events ce ON a.event_id = ce.event_id
            WHERE a.action LIKE 'reviewed_%'
            AND a.timestamp > now() - interval '7 days'
        """)
    )
    operator_activity = await session.execute(
        select(AuditTrail.operator_id, func.count())
        .where(AuditTrail.timestamp >= func.date_trunc("day", func.now()))
        .group_by(AuditTrail.operator_id)
    )

    return {
        "pending_count": pending.scalar() or 0,
        "reviewed_today": reviewed_today.scalar() or 0,
        "avg_review_hours": round(avg_review.scalar() or 0, 1),
        "operator_activity": {row[0]: row[1] for row in operator_activity.all()},
    }


# ======================================================================
# Materialized view operations
# ======================================================================


async def refresh_materialized_views(session: AsyncSession) -> None:
    """Refresh all materialized views. Call after each sweep cycle.

    Uses CONCURRENTLY so reads are not blocked during refresh.
    Requires the refresh_materialized_views() database function from migration 004.
    """
    await session.execute(text("SELECT refresh_materialized_views()"))
    await session.commit()


async def get_source_health_summary(session: AsyncSession) -> list[dict]:
    """Get per-source health stats from the materialized view (fast, no scan)."""
    result = await session.execute(
        text("SELECT * FROM mv_source_health ORDER BY last_observation_at DESC")
    )
    return [dict(row._mapping) for row in result]


async def get_hourly_observation_counts(
    session: AsyncSession,
    source_type: str | None = None,
    hours: int = 48,
) -> list[dict]:
    """Get hourly observation counts from the materialized view."""
    query = "SELECT * FROM mv_obs_hourly_counts WHERE hour > NOW() - make_interval(hours => :hours)"
    params: dict = {"hours": hours}
    if source_type:
        query += " AND source_type = :source_type"
        params["source_type"] = source_type
    query += " ORDER BY hour DESC"
    result = await session.execute(text(query), params)
    return [dict(row._mapping) for row in result]


async def get_events_daily_summary(
    session: AsyncSession,
    days: int = 30,
) -> list[dict]:
    """Get daily event summary from the materialized view."""
    result = await session.execute(
        text("SELECT * FROM mv_events_daily_summary WHERE day > NOW() - make_interval(days => :days) ORDER BY day DESC"),
        {"days": days},
    )
    return [dict(row._mapping) for row in result]


async def get_regional_activity(session: AsyncSession) -> list[dict]:
    """Get regional activity grid from the materialized view."""
    result = await session.execute(
        text("SELECT * FROM mv_regional_activity ORDER BY observation_count DESC LIMIT 500")
    )
    return [dict(row._mapping) for row in result]
