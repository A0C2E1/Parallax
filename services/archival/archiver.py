"""Automatic sweep archival to IPFS.

After each sweep completes:

1. Bundle the sweep's observations and events
2. Add the bundle to IPFS (content-addressed)
3. Store the CID in the sweep_records metadata column
4. Verify integrity by re-fetching and comparing hash

This runs as a post-sweep hook in the sweep runner.
Failures are logged but never block the pipeline (Crucix pattern).
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from services.archival.bundles import BundleBuilder
from services.archival.ipfs_client import IPFSClient, get_ipfs_client


class SweepArchiver:
    """Archives completed sweep data to IPFS.

    Designed to be called from the sweep runner's ``_execute_sweep`` method
    after all observations, events, and analyses have been persisted.  Every
    public method catches its own exceptions — archival failures never crash
    the pipeline.
    """

    def __init__(self, ipfs_client: IPFSClient | None = None):
        self.ipfs = ipfs_client or get_ipfs_client()
        self.builder = BundleBuilder()
        self.logger = logging.getLogger("sweep_archiver")
        self._stats: dict = {
            "archived": 0,
            "failed": 0,
            "verified": 0,
            "bytes_total": 0,
        }

    # ------------------------------------------------------------------
    # Primary entry point
    # ------------------------------------------------------------------

    async def archive_sweep(
        self,
        sweep_record: dict,
        observations: list,
        events: list,
        feature_vectors: list | None = None,
        session=None,
    ) -> str | None:
        """Archive a completed sweep to IPFS.

        Args:
            sweep_record:    Sweep metadata (``sweep_id``, timestamps, etc.).
            observations:    Observations from this sweep (dicts or models).
            events:          Candidate events generated (dicts or models).
            feature_vectors: Optional feature vectors for training archival.
            session:         Optional DB session to store the CID in the
                             sweep_records table.

        Returns:
            CID string if successful, ``None`` if archival was skipped or
            failed.
        """
        sweep_id = sweep_record.get("sweep_id", "?")

        if not await self.ipfs.is_available():
            self.logger.debug("IPFS not available — skipping archival")
            return None

        try:
            # 1. Build the bundle
            bundle = self.builder.build_sweep_bundle(
                sweep_record, observations, events, feature_vectors,
            )

            # 2. Add to IPFS
            cid = await self.ipfs.add_json(bundle, pin=True)

            if not cid:
                self._stats["failed"] += 1
                self.logger.warning("IPFS add returned no CID for sweep %s", sweep_id)
                return None

            bundle_bytes = self.builder.serialize(bundle)
            self._stats["archived"] += 1
            self._stats["bytes_total"] += len(bundle_bytes)

            self.logger.info(
                "Sweep archived: %s → CID %s… (%d KB)",
                sweep_id,
                cid[:20],
                len(bundle_bytes) // 1024,
            )

            # 3. Verify by re-reading
            verified = await self._verify_archive(cid)
            if verified:
                self._stats["verified"] += 1

            # 4. Store CID in the database
            if session is not None:
                await self._store_cid(session, sweep_id, cid)

            return cid

        except Exception as exc:
            self._stats["failed"] += 1
            self.logger.warning(
                "Sweep archival failed (non-fatal) for %s: %s", sweep_id, exc,
            )
            return None

    # ------------------------------------------------------------------
    # Verification
    # ------------------------------------------------------------------

    async def _verify_archive(self, cid: str) -> bool:
        """Re-fetch from IPFS and verify the content hash matches."""
        try:
            retrieved = await self.ipfs.get_json(cid)
            if not retrieved:
                self.logger.warning(
                    "Verification failed: could not retrieve %s", cid,
                )
                return False

            valid, msg = self.builder.verify_bundle(retrieved)
            if valid:
                self.logger.debug("Archive verified: %s… %s", cid[:20], msg)
            else:
                self.logger.error(
                    "Archive integrity failure: %s… %s", cid[:20], msg,
                )
            return valid

        except Exception as exc:
            self.logger.warning("Verification error for %s: %s", cid, exc)
            return False

    # ------------------------------------------------------------------
    # CID persistence
    # ------------------------------------------------------------------

    async def _store_cid(self, session, sweep_id: str, cid: str) -> None:
        """Write the IPFS CID into the sweep_records metadata JSONB column."""
        try:
            from sqlalchemy import text

            await session.execute(
                text(
                    "UPDATE sweep_records "
                    "SET metadata = jsonb_set("
                    "  COALESCE(metadata, '{}'),"
                    "  '{ipfs_cid}',"
                    "  :cid_json::jsonb"
                    ") "
                    "WHERE sweep_id = :sweep_id"
                ),
                {"sweep_id": sweep_id, "cid_json": json.dumps(cid)},
            )
            self.logger.debug(
                "CID stored in sweep_records for %s", sweep_id,
            )
        except Exception as exc:
            # Non-fatal — the CID is still in IPFS even if we can't record it
            self.logger.debug("CID storage failed for %s: %s", sweep_id, exc)

    # ------------------------------------------------------------------
    # Disaster recovery
    # ------------------------------------------------------------------

    async def restore_sweep_from_cid(self, cid: str) -> dict | None:
        """Retrieve and verify a sweep bundle from IPFS.

        Used for disaster recovery: if the database is lost, observations
        can be re-imported from IPFS archives.

        Returns:
            The verified bundle dict, or ``None`` on failure.
        """
        bundle = await self.ipfs.get_json(cid)
        if not bundle:
            self.logger.error("Could not retrieve bundle from CID %s", cid)
            return None

        valid, msg = self.builder.verify_bundle(bundle)
        if not valid:
            self.logger.error("Restored bundle fails integrity check: %s", msg)
            return None

        manifest = bundle.get("manifest", {})
        self.logger.info(
            "Restored bundle from %s…: %d observations, %d events",
            cid[:20],
            manifest.get("observation_count", 0),
            manifest.get("event_count", 0),
        )
        return bundle

    async def restore_and_import(self, cid: str, session) -> int:
        """Restore a sweep from IPFS and re-insert observations into the DB.

        Args:
            cid:     IPFS CID of the sweep bundle.
            session: Active DB session for insertion.

        Returns:
            Number of observations successfully re-imported.
        """
        bundle = await self.restore_sweep_from_cid(cid)
        if not bundle:
            return 0

        from services.db.repository import insert_observations_batch
        from services.shared.schemas import ObservationCreate

        imported: list[ObservationCreate] = []
        for obs_dict in bundle.get("observations", []):
            try:
                ts_raw = obs_dict.get("timestamp_start", "")
                ts = (
                    datetime.fromisoformat(ts_raw)
                    if isinstance(ts_raw, str) and ts_raw
                    else ts_raw
                )

                imported.append(ObservationCreate(
                    source_type=obs_dict.get("source_type", "api_external"),
                    source_name=obs_dict.get("source_name", "ipfs_restore"),
                    timestamp_start=ts,
                    lat=obs_dict.get("lat"),
                    lon=obs_dict.get("lon"),
                    altitude_m=obs_dict.get("altitude_m"),
                    signal_summary=obs_dict.get("signal_summary"),
                    confidence_raw=obs_dict.get("confidence_raw"),
                    sweep_id=obs_dict.get("sweep_id"),
                    metadata={"restored_from_ipfs": cid},
                ))
            except Exception:
                continue

        if not imported:
            self.logger.warning("No valid observations in bundle %s…", cid[:20])
            return 0

        ids = await insert_observations_batch(session, imported)
        self.logger.info(
            "Restored %d observations from IPFS CID %s…", len(ids), cid[:20],
        )
        return len(ids)

    # ------------------------------------------------------------------
    # Stats
    # ------------------------------------------------------------------

    def get_stats(self) -> dict:
        """Return cumulative archival statistics."""
        return {
            **self._stats,
            "bytes_total_mb": round(self._stats["bytes_total"] / 1e6, 2),
        }
