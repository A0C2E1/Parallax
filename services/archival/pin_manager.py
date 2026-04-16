"""IPFS pin management with retention policies.

Manages the lifecycle of pinned content on nexus-storage:

- **Sweep bundles**: retain for ``sweep_retention_days`` (default 7), then
  unpin so Kubo's garbage collector reclaims space.
- **Replay archives**: retain indefinitely (operator-created, explicitly
  valuable).
- **Manual pins**: never touched by automated cleanup.

Automatic cleanup is designed to run daily via a cron-like trigger or as a
post-sweep hook.

Storage budget
--------------
NFS allocation on nexus-storage: 500 GB.
Estimated per-sweep bundle: 1-5 MB (varies by observation count).
At 96 sweeps/day (15-min interval): ~100-500 MB/day.
7-day retention: ~0.7-3.5 GB of sweep bundles — well within budget.
Replay archives are typically 5-50 MB each and expected to be few.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from services.archival.bundles import SYSTEM_ID
from services.archival.ipfs_client import IPFSClient, get_ipfs_client


# ---------------------------------------------------------------------------
# Retention policy dataclass
# ---------------------------------------------------------------------------

_DEFAULT_SWEEP_RETENTION_DAYS = 7
_DEFAULT_MAX_STORAGE_GB = 50.0


# ---------------------------------------------------------------------------
# Pin manager
# ---------------------------------------------------------------------------


class PinManager:
    """Manages IPFS pin lifecycle and enforces retention policies.

    Sweep bundles older than ``sweep_retention_days`` are unpinned so that
    Kubo's GC can reclaim space.  Replay archives and unrecognised pins are
    never removed automatically.

    All methods are async and catch their own exceptions — pin management
    failures never crash the pipeline.
    """

    def __init__(
        self,
        ipfs_client: IPFSClient | None = None,
        sweep_retention_days: int = _DEFAULT_SWEEP_RETENTION_DAYS,
        max_storage_gb: float = _DEFAULT_MAX_STORAGE_GB,
    ):
        self.ipfs = ipfs_client or get_ipfs_client()
        self.sweep_retention_days = sweep_retention_days
        self.max_storage_gb = max_storage_gb
        self.logger = logging.getLogger("pin_manager")
        self._stats: dict = {
            "cleanup_runs": 0,
            "unpinned": 0,
            "gc_runs": 0,
            "errors": 0,
        }

    # ------------------------------------------------------------------
    # Primary cleanup: expire old sweep bundles via DB index
    # ------------------------------------------------------------------

    async def cleanup_expired_sweeps(self, session) -> dict:
        """Unpin sweep bundles older than the retention period.

        Queries ``sweep_records`` for rows whose ``metadata->>'ipfs_cid'``
        is populated and whose ``started_at`` is before the retention cutoff.
        Only sweep bundles are affected — replay archives are not stored in
        ``sweep_records`` and are therefore never unpinned by this method.

        Args:
            session: Active async DB session (read-only; no writes).

        Returns:
            ``{"unpinned": int, "skipped": int, "errors": int,
              "cutoff": str}``
        """
        cutoff = datetime.now(timezone.utc) - timedelta(
            days=self.sweep_retention_days,
        )

        self.logger.info(
            "Cleaning up sweep pins older than %d days (cutoff %s)",
            self.sweep_retention_days,
            cutoff.isoformat(),
        )

        try:
            from sqlalchemy import text

            result = await session.execute(
                text(
                    "SELECT sweep_id, metadata->>'ipfs_cid' AS cid, started_at "
                    "FROM sweep_records "
                    "WHERE metadata->>'ipfs_cid' IS NOT NULL "
                    "  AND started_at < :cutoff "
                    "ORDER BY started_at ASC"
                ),
                {"cutoff": cutoff},
            )
            rows = result.fetchall()
        except Exception as exc:
            self.logger.warning("Failed to query sweep CIDs: %s", exc)
            self._stats["errors"] += 1
            return {
                "unpinned": 0,
                "skipped": 0,
                "errors": 1,
                "cutoff": cutoff.isoformat(),
            }

        unpinned = 0
        skipped = 0
        errors = 0

        for row in rows:
            cid = row.cid if hasattr(row, "cid") else row[1]
            sweep_id = row.sweep_id if hasattr(row, "sweep_id") else row[0]

            if not cid:
                skipped += 1
                continue

            success = await self.ipfs.unpin(cid)
            if success:
                unpinned += 1
                self.logger.debug(
                    "Unpinned expired sweep: %s (CID %s...)",
                    sweep_id,
                    cid[:16],
                )
            else:
                # Unpin may fail because it was already unpinned or the CID
                # is unknown — both are acceptable.
                skipped += 1

        self._stats["cleanup_runs"] += 1
        self._stats["unpinned"] += unpinned
        self._stats["errors"] += errors

        if unpinned > 0:
            self.logger.info(
                "Cleanup complete: %d unpinned, %d skipped, %d errors",
                unpinned,
                skipped,
                errors,
            )

        return {
            "unpinned": unpinned,
            "skipped": skipped,
            "errors": errors,
            "cutoff": cutoff.isoformat(),
        }

    # ------------------------------------------------------------------
    # Full pin audit (IPFS-side scan)
    # ------------------------------------------------------------------

    async def audit_pins(self, scan_limit: int = 500) -> dict:
        """Scan pinned CIDs and classify them by type.

        Fetches each pinned CID's manifest to determine whether it is a
        sweep bundle, a replay archive, or an unrecognised object.

        Returns:
            ``{"sweep": int, "replay": int, "unknown": int,
              "total": int, "sweep_cids": [...], "replay_cids": [...]}``
        """
        pins = await self.ipfs.list_pins()
        total = len(pins)

        sweep_cids: list[dict] = []
        replay_cids: list[dict] = []
        unknown = 0

        for cid in pins[:scan_limit]:
            try:
                data = await self.ipfs.get_json(cid)
                if not isinstance(data, dict):
                    unknown += 1
                    continue

                manifest = data.get("manifest")
                if not manifest or manifest.get("system") != SYSTEM_ID:
                    unknown += 1
                    continue

                archive_type = manifest.get("archive_type", "sweep")
                entry = {
                    "cid": cid,
                    "created_at": manifest.get("created_at", ""),
                    "observation_count": manifest.get("observation_count", 0),
                    "content_hash": manifest.get("content_hash", "")[:16],
                }

                if archive_type == "replay":
                    entry["description"] = manifest.get("description", "")
                    entry["time_start"] = manifest.get("time_start", "")
                    entry["time_end"] = manifest.get("time_end", "")
                    replay_cids.append(entry)
                else:
                    entry["sweep_id"] = manifest.get("sweep_id", "")
                    entry["sweep_started_at"] = manifest.get(
                        "sweep_started_at", "",
                    )
                    sweep_cids.append(entry)

            except Exception:
                unknown += 1
                continue

        sweep_cids.sort(key=lambda e: e.get("created_at", ""), reverse=True)
        replay_cids.sort(key=lambda e: e.get("created_at", ""), reverse=True)

        self.logger.info(
            "Pin audit: %d total, %d sweep, %d replay, %d unknown",
            total,
            len(sweep_cids),
            len(replay_cids),
            unknown,
        )

        return {
            "total": total,
            "sweep": len(sweep_cids),
            "replay": len(replay_cids),
            "unknown": unknown,
            "sweep_cids": sweep_cids,
            "replay_cids": replay_cids,
        }

    # ------------------------------------------------------------------
    # Storage-pressure cleanup
    # ------------------------------------------------------------------

    async def enforce_storage_budget(self, session) -> dict:
        """If storage exceeds the budget, unpin oldest sweep bundles first.

        Checks current repo size against ``max_storage_gb``.  If over budget,
        unpins the oldest sweep bundles (by ``started_at``) one at a time
        until storage is within budget or no more sweep pins remain.

        This is a safety net — normal retention-based cleanup should keep
        usage well below the budget.

        Args:
            session: Active async DB session.

        Returns:
            ``{"over_budget": bool, "freed_count": int,
              "repo_size_mb": float, "budget_mb": float}``
        """
        budget_mb = self.max_storage_gb * 1024
        info = await self.ipfs.get_node_info()
        repo_mb = info.get("repo_size_mb", 0)

        if repo_mb <= budget_mb:
            return {
                "over_budget": False,
                "freed_count": 0,
                "repo_size_mb": repo_mb,
                "budget_mb": budget_mb,
            }

        self.logger.warning(
            "Storage over budget: %.1f MB / %.0f MB — evicting oldest sweeps",
            repo_mb,
            budget_mb,
        )

        try:
            from sqlalchemy import text

            result = await session.execute(
                text(
                    "SELECT sweep_id, metadata->>'ipfs_cid' AS cid "
                    "FROM sweep_records "
                    "WHERE metadata->>'ipfs_cid' IS NOT NULL "
                    "ORDER BY started_at ASC "
                    "LIMIT 50"
                ),
            )
            rows = result.fetchall()
        except Exception as exc:
            self.logger.warning("Cannot query sweep CIDs for eviction: %s", exc)
            return {
                "over_budget": True,
                "freed_count": 0,
                "repo_size_mb": repo_mb,
                "budget_mb": budget_mb,
            }

        freed = 0
        for row in rows:
            cid = row.cid if hasattr(row, "cid") else row[1]
            if not cid:
                continue

            success = await self.ipfs.unpin(cid)
            if success:
                freed += 1
                self._stats["unpinned"] += 1

            # Re-check after each unpin (GC hasn't run yet, but we track count)
            if freed >= 20:
                break

        if freed > 0:
            # Trigger GC to actually reclaim space
            await self.run_gc()
            self.logger.info("Evicted %d sweep bundles to free space", freed)

        return {
            "over_budget": True,
            "freed_count": freed,
            "repo_size_mb": repo_mb,
            "budget_mb": budget_mb,
        }

    # ------------------------------------------------------------------
    # Garbage collection
    # ------------------------------------------------------------------

    async def run_gc(self) -> dict:
        """Trigger IPFS garbage collection to reclaim unpinned objects.

        Should be called after ``cleanup_expired_sweeps`` or
        ``enforce_storage_budget`` to actually free disk space.

        Returns:
            ``{"success": bool, "error": str | None}``
        """
        try:
            client = await self.ipfs._get_client()
            resp = await client.post("/api/v0/repo/gc")
            resp.raise_for_status()
            self._stats["gc_runs"] += 1
            self.logger.info("IPFS garbage collection completed")
            return {"success": True, "error": None}
        except Exception as exc:
            self._stats["errors"] += 1
            self.logger.warning("IPFS garbage collection failed: %s", exc)
            return {"success": False, "error": str(exc)}

    # ------------------------------------------------------------------
    # Full maintenance cycle
    # ------------------------------------------------------------------

    async def run_maintenance(self, session) -> dict:
        """Run a complete maintenance cycle.

        Sequence:
        1. Unpin sweep bundles past retention
        2. Enforce storage budget (if still over)
        3. Run garbage collection
        4. Report storage status

        Designed to run daily via cron or as a periodic post-sweep hook.

        Args:
            session: Active async DB session.

        Returns:
            Combined results from each step.
        """
        self.logger.info("Starting pin maintenance cycle")

        cleanup = await self.cleanup_expired_sweeps(session)
        budget = await self.enforce_storage_budget(session)

        gc_needed = cleanup["unpinned"] > 0 or budget["freed_count"] > 0
        gc = await self.run_gc() if gc_needed else {"success": True, "error": None}

        usage = await self.get_storage_usage()

        self.logger.info(
            "Maintenance complete: %d unpinned, %d evicted, GC=%s, "
            "usage=%.1f MB / %.0f MB",
            cleanup["unpinned"],
            budget["freed_count"],
            gc["success"],
            usage["repo_size_mb"],
            usage["budget_mb"],
        )

        return {
            "cleanup": cleanup,
            "budget": budget,
            "gc": gc,
            "usage": usage,
        }

    # ------------------------------------------------------------------
    # Storage info
    # ------------------------------------------------------------------

    async def get_storage_usage(self) -> dict:
        """Return current IPFS storage utilisation metrics.

        Returns:
            ``{"repo_size_mb": float, "storage_max_mb": float,
              "usage_pct": float, "num_objects": int,
              "pinned_count": int, "budget_mb": float,
              "budget_usage_pct": float}``
        """
        info = await self.ipfs.get_node_info()
        pins = await self.ipfs.list_pins()

        repo_mb = info.get("repo_size_mb", 0)
        storage_max_mb = info.get("storage_max_mb", 0)
        budget_mb = self.max_storage_gb * 1024

        return {
            "repo_size_mb": repo_mb,
            "storage_max_mb": storage_max_mb,
            "usage_pct": round(
                repo_mb / max(storage_max_mb, 1) * 100, 1,
            ),
            "num_objects": info.get("num_objects", 0),
            "pinned_count": len(pins),
            "budget_mb": budget_mb,
            "budget_usage_pct": round(
                repo_mb / max(budget_mb, 1) * 100, 1,
            ),
        }

    # ------------------------------------------------------------------
    # Stats
    # ------------------------------------------------------------------

    def get_stats(self) -> dict:
        """Return cumulative pin management statistics."""
        return dict(self._stats)
