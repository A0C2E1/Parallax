"""IPFS archival management endpoints.

Provides operator access to the content-addressed archival layer:

- IPFS node status and storage metrics
- Archived sweep listing (CID lookups via sweep_records)
- Replay archive CRUD (create, list, retrieve, download, verify)
- Disaster recovery (restore observations from a CID)
- Pin management and garbage collection
"""

from __future__ import annotations

import logging
import os
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.auth import Role, get_current_user, require_role
from services.api.deps import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/archive", tags=["archive"])


# ---------------------------------------------------------------------------
# Lazy service accessors (avoid import-time IPFS connection)
# ---------------------------------------------------------------------------


def _get_ipfs():
    from services.archival.ipfs_client import get_ipfs_client

    return get_ipfs_client()


def _get_archiver():
    from services.archival.archiver import SweepArchiver

    return SweepArchiver()


def _get_replay_builder():
    from services.archival.replay_archive import ReplayArchiveBuilder

    return ReplayArchiveBuilder()


def _get_pin_manager():
    from services.archival.pin_manager import PinManager

    retention = int(os.environ.get("IPFS_SWEEP_RETENTION_DAYS", "7"))
    budget = float(os.environ.get("IPFS_MAX_STORAGE_GB", "50"))
    return PinManager(sweep_retention_days=retention, max_storage_gb=budget)


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class ArchiveStatusResponse(BaseModel):
    available: bool
    peer_id: str = ""
    repo_size_mb: float = 0
    pinned_count: int = 0
    storage_usage_pct: float = 0
    budget_mb: float = 0
    budget_usage_pct: float = 0
    archiver_stats: dict = {}


class ArchivedSweepEntry(BaseModel):
    sweep_id: str
    cid: str
    started_at: str
    completed_at: str | None = None
    observation_count: int = 0


class ReplayArchiveRequest(BaseModel):
    time_start: datetime
    time_end: datetime
    description: str = ""
    bbox: list[float] | None = Field(
        None,
        description="Bounding box [min_lon, min_lat, max_lon, max_lat]",
        min_length=4,
        max_length=4,
    )
    include_historical: bool = True


class ReplayArchiveResponse(BaseModel):
    cid: str | None
    manifest: dict
    size_kb: float = 0
    verified: bool = False


class VerifyResponse(BaseModel):
    valid: bool
    message: str


class RestoreResponse(BaseModel):
    observations_restored: int


class CleanupResponse(BaseModel):
    unpinned: int
    skipped: int = 0
    errors: int
    cutoff: str


class GCResponse(BaseModel):
    success: bool
    error: str | None = None


# ---------------------------------------------------------------------------
# GET /status — IPFS node status and storage usage
# ---------------------------------------------------------------------------


@router.get(
    "/status",
    response_model=ArchiveStatusResponse,
    summary="IPFS node status",
    description="Returns IPFS daemon availability, storage usage, pin count, "
    "and cumulative archiver statistics.",
)
async def archive_status(_user: dict = Depends(get_current_user)):
    ipfs = _get_ipfs()
    available = await ipfs.is_available()

    if not available:
        return ArchiveStatusResponse(
            available=False,
            archiver_stats=_get_archiver().get_stats(),
        )

    pm = _get_pin_manager()
    usage = await pm.get_storage_usage()

    return ArchiveStatusResponse(
        available=True,
        peer_id=((await ipfs.get_node_info()).get("peer_id", "")),
        repo_size_mb=usage["repo_size_mb"],
        pinned_count=usage["pinned_count"],
        storage_usage_pct=usage["usage_pct"],
        budget_mb=usage["budget_mb"],
        budget_usage_pct=usage["budget_usage_pct"],
        archiver_stats=_get_archiver().get_stats(),
    )


# ---------------------------------------------------------------------------
# GET /sweeps — list archived sweeps with CIDs
# ---------------------------------------------------------------------------


@router.get(
    "/sweeps",
    response_model=list[ArchivedSweepEntry],
    summary="List archived sweeps",
    description="List sweep records that have an IPFS CID stored in metadata.",
)
async def list_archived_sweeps(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import text

    result = await db.execute(
        text(
            "SELECT sweep_id, metadata->>'ipfs_cid' AS cid, "
            "       started_at, completed_at, observation_count "
            "FROM sweep_records "
            "WHERE metadata->>'ipfs_cid' IS NOT NULL "
            "ORDER BY started_at DESC "
            "LIMIT :limit OFFSET :offset"
        ),
        {"limit": limit, "offset": offset},
    )

    return [
        ArchivedSweepEntry(
            sweep_id=row.sweep_id,
            cid=row.cid,
            started_at=row.started_at.isoformat() if row.started_at else "",
            completed_at=row.completed_at.isoformat() if row.completed_at else None,
            observation_count=row.observation_count or 0,
        )
        for row in result.fetchall()
    ]


# ---------------------------------------------------------------------------
# GET /archives — list replay archives
# ---------------------------------------------------------------------------


@router.get(
    "/archives",
    summary="List replay archives",
    description="Scan pinned IPFS CIDs for orbital-sigint replay archives.",
)
async def list_archives(_user: dict = Depends(get_current_user)):
    builder = _get_replay_builder()
    return await builder.list_archives()


# ---------------------------------------------------------------------------
# POST /archives — create a new replay archive
# ---------------------------------------------------------------------------


@router.post(
    "/archives",
    response_model=ReplayArchiveResponse,
    status_code=201,
    summary="Create replay archive",
    description="Build a replay archive for the given time range and publish "
    "it to IPFS. Returns the CID and manifest.",
)
async def create_archive(
    body: ReplayArchiveRequest,
    _user: dict = Depends(require_role(Role.OPERATOR)),
    db: AsyncSession = Depends(get_db),
):
    if body.time_end <= body.time_start:
        raise HTTPException(400, "time_end must be after time_start")

    bbox = tuple(body.bbox) if body.bbox else None
    builder = _get_replay_builder()

    result = await builder.build_and_publish(
        session=db,
        time_start=body.time_start,
        time_end=body.time_end,
        description=body.description,
        bbox=bbox,
        include_historical=body.include_historical,
    )

    return ReplayArchiveResponse(**result)


# ---------------------------------------------------------------------------
# GET /archives/{cid} — get archive manifest
# ---------------------------------------------------------------------------


@router.get(
    "/archives/{cid}",
    summary="Get archive manifest",
    description="Fetch the manifest of an archive by CID without downloading "
    "the full observation data.",
    responses={404: {"description": "Archive not found or not a valid bundle"}},
)
async def get_archive_manifest(cid: str):
    ipfs = _get_ipfs()
    data = await ipfs.get_json(cid)

    if not data or not isinstance(data, dict) or "manifest" not in data:
        raise HTTPException(404, f"No valid archive found at CID {cid}")

    return data["manifest"]


# ---------------------------------------------------------------------------
# GET /archives/{cid}/download — download full archive
# ---------------------------------------------------------------------------


@router.get(
    "/archives/{cid}/download",
    summary="Download full archive",
    description="Retrieve the complete archive (observations + events + "
    "historical) from IPFS. May be large.",
    responses={404: {"description": "Archive not found"}},
)
async def download_archive(cid: str):
    builder = _get_replay_builder()
    data = await builder.retrieve_archive(cid)

    if data is None:
        raise HTTPException(404, f"Archive not found or integrity check failed for CID {cid}")

    return data


# ---------------------------------------------------------------------------
# POST /archives/{cid}/verify — verify archive integrity
# ---------------------------------------------------------------------------


@router.post(
    "/archives/{cid}/verify",
    response_model=VerifyResponse,
    summary="Verify archive integrity",
    description="Re-fetch the archive from IPFS and verify the SHA-256 "
    "content hash against the manifest.",
    responses={404: {"description": "Archive not found"}},
)
async def verify_archive(cid: str):
    ipfs = _get_ipfs()
    data = await ipfs.get_json(cid)

    if not data or not isinstance(data, dict) or "manifest" not in data:
        raise HTTPException(404, f"No valid archive found at CID {cid}")

    from services.archival.bundles import BundleBuilder

    valid, message = BundleBuilder().verify_bundle(data)
    return VerifyResponse(valid=valid, message=message)


# ---------------------------------------------------------------------------
# POST /archives/{cid}/restore — restore observations from archive
# ---------------------------------------------------------------------------


@router.post(
    "/archives/{cid}/restore",
    response_model=RestoreResponse,
    summary="Restore observations from archive",
    description="Fetch the archive from IPFS and re-import its observations "
    "into the database. Used for disaster recovery.",
    responses={404: {"description": "Archive not found"}},
)
async def restore_archive(
    cid: str,
    _user: dict = Depends(require_role(Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    archiver = _get_archiver()
    count = await archiver.restore_and_import(cid, db)

    if count == 0:
        raise HTTPException(
            404,
            f"No observations restored from CID {cid} "
            "(archive not found, integrity failure, or empty)",
        )

    return RestoreResponse(observations_restored=count)


# ---------------------------------------------------------------------------
# POST /cleanup — run retention cleanup
# ---------------------------------------------------------------------------


@router.post(
    "/cleanup",
    response_model=CleanupResponse,
    summary="Run retention cleanup",
    description="Unpin sweep bundles older than the configured retention "
    "period. Replay archives are never affected.",
)
async def run_cleanup(
    _user: dict = Depends(require_role(Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    pm = _get_pin_manager()
    result = await pm.cleanup_expired_sweeps(db)
    return CleanupResponse(**result)


# ---------------------------------------------------------------------------
# POST /gc — trigger garbage collection
# ---------------------------------------------------------------------------


@router.post(
    "/gc",
    response_model=GCResponse,
    summary="Trigger IPFS garbage collection",
    description="Ask the Kubo daemon to reclaim disk space from unpinned "
    "objects. Run after /cleanup for best effect.",
)
async def run_gc(_user: dict = Depends(require_role(Role.ADMIN))):
    pm = _get_pin_manager()
    result = await pm.run_gc()
    return GCResponse(**result)


# ---------------------------------------------------------------------------
# GET /pins — list all pinned CIDs
# ---------------------------------------------------------------------------


@router.get(
    "/pins",
    summary="List pinned CIDs",
    description="Return all CIDs currently pinned on the IPFS node.",
)
async def list_pins():
    ipfs = _get_ipfs()
    pins = await ipfs.list_pins()
    return pins
