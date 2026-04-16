"""Replay archive builder.

Creates IPFS-backed archives of arbitrary time ranges.  These are shareable,
verifiable packages that contain everything needed to replay a period:

- All observations within the time range
- All candidate events
- Historical reference events (for evaluation context)
- System metadata (active model versions, rule configurations)

Use cases:

- Share a conflict analysis period with a collaborator (just give them the CID)
- Archive a case study for later review
- Create training / evaluation datasets
- Disaster recovery (re-import observations from CID)
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from services.archival.bundles import BundleBuilder
from services.archival.ipfs_client import IPFSClient, get_ipfs_client


# ---------------------------------------------------------------------------
# ORM row conversion
# ---------------------------------------------------------------------------


def _row_to_dict(row: object) -> dict:
    """Convert a SQLAlchemy model instance to a JSON-safe dict.

    Handles ORM mapped objects, Row/RowMapping proxies, and plain dicts.
    """
    if hasattr(row, "model_dump"):
        # Pydantic model
        return row.model_dump(mode="json")

    if hasattr(row, "__dict__"):
        d = {k: v for k, v in row.__dict__.items() if not k.startswith("_")}
    elif hasattr(row, "_mapping"):
        d = dict(row._mapping)
    else:
        d = dict(row) if hasattr(row, "keys") else {}

    # Make values JSON-serializable
    cleaned: dict = {}
    for k, v in d.items():
        if isinstance(v, datetime):
            cleaned[k] = v.isoformat()
        elif isinstance(v, (str, int, float, bool, type(None), list, dict)):
            cleaned[k] = v
        else:
            cleaned[k] = str(v)
    return cleaned


# ---------------------------------------------------------------------------
# System metadata collection
# ---------------------------------------------------------------------------


def _collect_system_metadata() -> dict:
    """Gather model versions and rule config for the archive manifest.

    Best-effort: returns whatever is available without crashing.
    """
    meta: dict = {}

    try:
        from services.inference.registry import get_model_registry

        registry = get_model_registry()
        active = registry.get_active_models()
        meta["active_models"] = [
            {
                "model_id": m.get("model_id", ""),
                "model_type": m.get("metadata", {}).get("model_type", ""),
                "version": m.get("version", ""),
            }
            for m in active
        ]
    except Exception:
        meta["active_models"] = []

    try:
        from services.rules_engine.pipeline import RulesPipeline

        pipeline = RulesPipeline.__new__(RulesPipeline)
        if hasattr(pipeline, "engine") and pipeline.engine:
            meta["rules_count"] = len(pipeline.engine.rules)
    except Exception:
        pass

    return meta


# ---------------------------------------------------------------------------
# Replay archive builder
# ---------------------------------------------------------------------------


class ReplayArchiveBuilder:
    """Builds and publishes replay archives to IPFS.

    A replay archive packages observations, candidate events, and historical
    reference events for an arbitrary time window into a content-addressed
    IPFS object.  The returned CID is all a collaborator needs to retrieve
    the full dataset.
    """

    def __init__(self, ipfs_client: IPFSClient | None = None):
        self.ipfs = ipfs_client or get_ipfs_client()
        self.builder = BundleBuilder()
        self.logger = logging.getLogger("replay_archive")
        self._stats: dict = {
            "archives_built": 0,
            "archives_published": 0,
            "failed": 0,
            "bytes_total": 0,
        }

    # ------------------------------------------------------------------
    # Build & publish
    # ------------------------------------------------------------------

    async def build_and_publish(
        self,
        session,
        time_start: datetime,
        time_end: datetime,
        *,
        description: str = "",
        bbox: tuple[float, float, float, float] | None = None,
        source_types: list[str] | None = None,
        include_historical: bool = True,
        include_system_metadata: bool = True,
        observation_limit: int = 50_000,
        event_limit: int = 10_000,
        historical_limit: int = 50_000,
    ) -> dict:
        """Build a replay archive from DB data and publish it to IPFS.

        Args:
            session:                  Active async DB session.
            time_start:               Start of the replay window (inclusive).
            time_end:                 End of the replay window (inclusive).
            description:              Free-text description of the archive.
            bbox:                     Optional ``(min_lon, min_lat, max_lon, max_lat)``.
            source_types:             Optional filter for specific source types.
            include_historical:       Include historical reference events.
            include_system_metadata:  Attach model/rule metadata to manifest.
            observation_limit:        Max observations to include.
            event_limit:              Max candidate events to include.
            historical_limit:         Max historical events to include.

        Returns:
            ``{"cid": str | None, "manifest": dict, "size_kb": float,
              "verified": bool}``
        """
        self.logger.info(
            "Building replay archive: %s to %s",
            time_start.isoformat(),
            time_end.isoformat(),
        )

        from services.db.repository import (
            get_candidate_events,
            get_historical_events,
            get_observations,
        )

        # ---- Gather data ----

        obs_kwargs: dict = {
            "time_start": time_start,
            "time_end": time_end,
            "limit": observation_limit,
        }
        if bbox is not None:
            obs_kwargs["bbox"] = bbox
        if source_types:
            # get_observations takes a single source_type; iterate and merge
            obs_rows: list = []
            for st in source_types:
                rows = await get_observations(
                    session, source_type=st, **obs_kwargs,
                )
                obs_rows.extend(rows)
        else:
            obs_rows = await get_observations(session, **obs_kwargs)

        obs_dicts = [_row_to_dict(o) for o in obs_rows]

        event_rows = await get_candidate_events(
            session,
            time_start=time_start,
            time_end=time_end,
            limit=event_limit,
        )
        event_dicts = [_row_to_dict(e) for e in event_rows]

        hist_dicts: list[dict] = []
        if include_historical:
            hist_kwargs: dict = {
                "time_start": time_start,
                "time_end": time_end,
                "limit": historical_limit,
            }
            if bbox is not None:
                hist_kwargs["bbox"] = bbox
            hist_rows = await get_historical_events(session, **hist_kwargs)
            hist_dicts = [_row_to_dict(h) for h in hist_rows]

        # ---- Build archive ----

        archive = self.builder.build_replay_archive(
            observations=obs_dicts,
            events=event_dicts,
            historical_events=hist_dicts,
            time_start=time_start.isoformat(),
            time_end=time_end.isoformat(),
            description=description,
        )

        if include_system_metadata:
            archive["manifest"]["system_metadata"] = _collect_system_metadata()

        self._stats["archives_built"] += 1
        bundle_bytes = self.builder.serialize(archive)
        size_kb = len(bundle_bytes) / 1024

        self.logger.info(
            "Replay archive built: %d obs, %d events, %d historical, %.0f KB",
            len(obs_dicts),
            len(event_dicts),
            len(hist_dicts),
            size_kb,
        )

        # ---- Publish to IPFS ----

        if not await self.ipfs.is_available():
            self.logger.warning("IPFS not available — archive built but not published")
            return {
                "cid": None,
                "manifest": archive["manifest"],
                "size_kb": round(size_kb, 1),
                "verified": False,
            }

        cid = await self.ipfs.add_json(archive, pin=True)

        if not cid:
            self._stats["failed"] += 1
            return {
                "cid": None,
                "manifest": archive["manifest"],
                "size_kb": round(size_kb, 1),
                "verified": False,
            }

        # ---- Verify ----

        verified = await self._verify(cid)

        self._stats["archives_published"] += 1
        self._stats["bytes_total"] += len(bundle_bytes)

        self.logger.info(
            "Replay archive published: CID %s... "
            "(%d obs, %d events, %d hist, %.0f KB, verified=%s)",
            cid[:20],
            len(obs_dicts),
            len(event_dicts),
            len(hist_dicts),
            size_kb,
            verified,
        )

        return {
            "cid": cid,
            "manifest": archive["manifest"],
            "size_kb": round(size_kb, 1),
            "verified": verified,
        }

    # ------------------------------------------------------------------
    # Build-only (no IPFS)
    # ------------------------------------------------------------------

    async def build_local(
        self,
        session,
        time_start: datetime,
        time_end: datetime,
        **kwargs,
    ) -> dict:
        """Build a replay archive dict without publishing to IPFS.

        Useful for preview, local export, or when IPFS is unavailable.
        Accepts the same keyword arguments as :meth:`build_and_publish`.

        Returns:
            The complete archive dict (not an IPFS result wrapper).
        """
        from services.db.repository import (
            get_candidate_events,
            get_historical_events,
            get_observations,
        )

        include_historical = kwargs.get("include_historical", True)
        bbox = kwargs.get("bbox")
        description = kwargs.get("description", "")
        observation_limit = kwargs.get("observation_limit", 50_000)
        event_limit = kwargs.get("event_limit", 10_000)
        historical_limit = kwargs.get("historical_limit", 50_000)

        obs_rows = await get_observations(
            session,
            time_start=time_start,
            time_end=time_end,
            bbox=bbox,
            limit=observation_limit,
        )
        event_rows = await get_candidate_events(
            session,
            time_start=time_start,
            time_end=time_end,
            limit=event_limit,
        )

        hist_dicts: list[dict] = []
        if include_historical:
            hist_kwargs: dict = {
                "time_start": time_start,
                "time_end": time_end,
                "limit": historical_limit,
            }
            if bbox is not None:
                hist_kwargs["bbox"] = bbox
            hist_rows = await get_historical_events(session, **hist_kwargs)
            hist_dicts = [_row_to_dict(h) for h in hist_rows]

        archive = self.builder.build_replay_archive(
            observations=[_row_to_dict(o) for o in obs_rows],
            events=[_row_to_dict(e) for e in event_rows],
            historical_events=hist_dicts,
            time_start=time_start.isoformat(),
            time_end=time_end.isoformat(),
            description=description,
        )

        self._stats["archives_built"] += 1
        return archive

    # ------------------------------------------------------------------
    # Listing & retrieval
    # ------------------------------------------------------------------

    async def list_archives(self, scan_limit: int = 100) -> list[dict]:
        """List orbital-sigint archives found among pinned IPFS CIDs.

        Scans up to *scan_limit* pins, fetching each to check whether it
        contains an ``orbital-sigint`` manifest.  Returns a list of summary
        dicts sorted by ``created_at`` descending.
        """
        if not await self.ipfs.is_available():
            return []

        pins = await self.ipfs.list_pins()
        archives: list[dict] = []

        for cid in pins[:scan_limit]:
            try:
                data = await self.ipfs.get_json(cid)
                if not isinstance(data, dict):
                    continue

                manifest = data.get("manifest")
                if not manifest or manifest.get("system") != "orbital-sigint":
                    continue

                archives.append({
                    "cid": cid,
                    "type": manifest.get("archive_type", "sweep"),
                    "sweep_id": manifest.get("sweep_id", ""),
                    "description": manifest.get("description", ""),
                    "time_start": manifest.get(
                        "time_start",
                        manifest.get("sweep_started_at", ""),
                    ),
                    "time_end": manifest.get(
                        "time_end",
                        manifest.get("sweep_completed_at", ""),
                    ),
                    "observation_count": manifest.get("observation_count", 0),
                    "event_count": manifest.get("event_count", 0),
                    "historical_count": manifest.get("historical_count", 0),
                    "source_types": manifest.get("source_types", []),
                    "content_hash": manifest.get("content_hash", "")[:16],
                    "created_at": manifest.get("created_at", ""),
                })
            except Exception:
                continue

        archives.sort(key=lambda a: a.get("created_at", ""), reverse=True)
        return archives

    async def retrieve_archive(self, cid: str) -> dict | None:
        """Fetch a replay archive from IPFS and verify its integrity.

        Returns:
            The verified archive dict, or ``None`` if retrieval or
            verification fails.
        """
        data = await self.ipfs.get_json(cid)
        if not data:
            self.logger.error("Could not retrieve archive from CID %s", cid)
            return None

        valid, msg = self.builder.verify_bundle(data)
        if not valid:
            self.logger.error("Archive integrity check failed for %s: %s", cid, msg)
            return None

        manifest = data.get("manifest", {})
        self.logger.info(
            "Retrieved archive %s...: %d obs, %d events, %d historical",
            cid[:20],
            manifest.get("observation_count", 0),
            manifest.get("event_count", 0),
            manifest.get("historical_count", 0),
        )
        return data

    # ------------------------------------------------------------------
    # Verification
    # ------------------------------------------------------------------

    async def _verify(self, cid: str) -> bool:
        """Re-fetch from IPFS and verify the content hash."""
        try:
            retrieved = await self.ipfs.get_json(cid)
            if not retrieved:
                self.logger.warning(
                    "Verification failed: could not retrieve %s", cid,
                )
                return False

            valid, msg = self.builder.verify_bundle(retrieved)
            if not valid:
                self.logger.error(
                    "Archive integrity failure: %s... %s", cid[:20], msg,
                )
            return valid

        except Exception as exc:
            self.logger.warning("Verification error for %s: %s", cid, exc)
            return False

    # ------------------------------------------------------------------
    # Stats
    # ------------------------------------------------------------------

    def get_stats(self) -> dict:
        """Return cumulative replay archive statistics."""
        return {
            **self._stats,
            "bytes_total_mb": round(self._stats["bytes_total"] / 1e6, 2),
        }
