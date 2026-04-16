"""Observation bundle format for IPFS archival.

A bundle is a self-contained snapshot of one sweep cycle's data:

- Sweep metadata (ID, timestamps, source list)
- All observations from the sweep
- All candidate events generated during the sweep
- Feature vectors (optional, for model training archival)
- SHA-256 integrity hash of the content

Bundle format: JSON (compact, UTF-8 encoded)
Naming: ``sweep_{sweep_id}_{timestamp}.json``

The bundle is content-addressed via IPFS CID, which means:

- Same data always produces the same CID
- Any modification changes the CID
- CID stored in sweep_records table for verification
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from uuid import UUID

from pydantic import BaseModel


# ---------------------------------------------------------------------------
# Bundle manifest
# ---------------------------------------------------------------------------

BUNDLE_VERSION = "1.0"
SYSTEM_ID = "orbital-sigint"


@dataclass
class BundleManifest:
    """Metadata header for an observation bundle."""

    bundle_version: str = BUNDLE_VERSION
    system: str = SYSTEM_ID
    sweep_id: str = ""
    sweep_started_at: str = ""
    sweep_completed_at: str = ""
    observation_count: int = 0
    event_count: int = 0
    source_types: list[str] = field(default_factory=list)
    content_hash: str = ""  # SHA-256 of observations + events payload
    created_at: str = ""
    node_id: str = "nexus-admin"

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------


def _serialize_default(obj: object) -> str:
    """JSON default serializer for UUIDs, datetimes, enums, and Pydantic models."""
    if isinstance(obj, UUID):
        return str(obj)
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, BaseModel):
        return obj.model_dump(mode="json")
    if hasattr(obj, "value"):
        return obj.value
    return str(obj)


def _canonical_json(obj: dict | list) -> bytes:
    """Produce deterministic JSON bytes for hashing.

    Uses sorted keys and compact separators so the same logical content
    always yields the same byte sequence (and therefore the same SHA-256
    and the same IPFS CID).
    """
    return json.dumps(
        obj, default=_serialize_default, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")


def _content_hash(payload: bytes) -> str:
    """SHA-256 hex digest of *payload*."""
    return hashlib.sha256(payload).hexdigest()


# ---------------------------------------------------------------------------
# Observation / event cleaning
# ---------------------------------------------------------------------------


def _clean_observation(obs: dict | BaseModel) -> dict:
    """Normalize an observation for archival.

    Strips internal-only fields (ingested_at, metadata) and converts
    UUIDs / enums to plain strings.  Accepts either a dict or a Pydantic
    model instance.
    """
    if isinstance(obs, BaseModel):
        d = obs.model_dump(mode="json")
    elif hasattr(obs, "__dict__") and not isinstance(obs, dict):
        d = {k: v for k, v in obs.__dict__.items() if not k.startswith("_")}
    else:
        d = dict(obs)

    return {
        "observation_id": str(d.get("observation_id", "")),
        "source_type": str(d.get("source_type", "")),
        "source_name": d.get("source_name", ""),
        "timestamp_start": str(d.get("timestamp_start", "")),
        "timestamp_end": str(d["timestamp_end"]) if d.get("timestamp_end") else None,
        "lat": d.get("lat"),
        "lon": d.get("lon"),
        "altitude_m": d.get("altitude_m"),
        "signal_summary": d.get("signal_summary"),
        "confidence_raw": d.get("confidence_raw"),
        "sweep_id": d.get("sweep_id"),
    }


def _clean_event(event: dict | BaseModel) -> dict:
    """Normalize a candidate event for archival."""
    if isinstance(event, BaseModel):
        d = event.model_dump(mode="json")
    elif hasattr(event, "__dict__") and not isinstance(event, dict):
        d = {k: v for k, v in event.__dict__.items() if not k.startswith("_")}
    else:
        d = dict(event)

    return {
        "event_id": str(d.get("event_id", "")),
        "event_type_candidate": d.get("event_type_candidate", ""),
        "alert_tier": str(d.get("alert_tier", "")),
        "time_window_start": str(d.get("time_window_start", "")),
        "time_window_end": str(d.get("time_window_end", "")),
        "lat": d.get("lat"),
        "lon": d.get("lon"),
        "confidence_score": d.get("confidence_score"),
        "source_count": d.get("source_count"),
        "domain_count": d.get("domain_count"),
        "explanation_summary": d.get("explanation_summary"),
        "model_version": d.get("model_version"),
    }


def _clean_historical(hist: dict | BaseModel) -> dict:
    """Normalize a historical reference event for archival."""
    if isinstance(hist, BaseModel):
        d = hist.model_dump(mode="json")
    elif hasattr(hist, "__dict__") and not isinstance(hist, dict):
        d = {k: v for k, v in hist.__dict__.items() if not k.startswith("_")}
    else:
        d = dict(hist)

    return {
        "reference_event_id": str(d.get("reference_event_id", "")),
        "event_label": d.get("event_label", ""),
        "event_class": d.get("event_class", ""),
        "datetime": str(d.get("datetime", "")),
        "lat": d.get("lat"),
        "lon": d.get("lon"),
        "source_provenance": d.get("source_provenance", ""),
    }


def _clean_feature_vector(fv: dict | BaseModel) -> dict:
    """Normalize a feature vector for archival."""
    if isinstance(fv, BaseModel):
        d = fv.model_dump(mode="json")
    elif hasattr(fv, "__dict__") and not isinstance(fv, dict):
        d = {k: v for k, v in fv.__dict__.items() if not k.startswith("_")}
    else:
        d = dict(fv)

    return {
        "observation_id": str(d.get("observation_id", "")),
        "feature_type": d.get("feature_type", ""),
        "features": d.get("features"),
        "model_version": d.get("model_version", ""),
    }


# ---------------------------------------------------------------------------
# Bundle builder
# ---------------------------------------------------------------------------


class BundleBuilder:
    """Builds self-contained observation bundles from sweep data.

    Each bundle is a plain dict ready for ``IPFSClient.add_json()`` or
    direct JSON serialization to disk.  The manifest includes a SHA-256
    content hash so integrity can be verified after retrieval.
    """

    def __init__(self):
        self.logger = logging.getLogger("bundle_builder")

    # ------------------------------------------------------------------
    # Sweep bundle
    # ------------------------------------------------------------------

    def build_sweep_bundle(
        self,
        sweep_record: dict,
        observations: list,
        events: list,
        feature_vectors: list | None = None,
    ) -> dict:
        """Build a complete bundle for a single sweep cycle.

        Args:
            sweep_record:    Sweep metadata dict (must contain ``sweep_id``,
                             ``started_at``, ``completed_at``).
            observations:    Observation dicts or Pydantic models from this sweep.
            events:          Candidate event dicts or models generated during
                             this sweep.
            feature_vectors: Optional feature vectors for model-training archival.

        Returns:
            Complete bundle dict ready for IPFS storage.
        """
        clean_obs = [_clean_observation(o) for o in observations]
        clean_events = [_clean_event(e) for e in events]
        clean_fv = (
            [_clean_feature_vector(f) for f in feature_vectors]
            if feature_vectors
            else []
        )

        # Deterministic content hash (observations + events + feature vectors)
        hashable = {"observations": clean_obs, "events": clean_events}
        if clean_fv:
            hashable["feature_vectors"] = clean_fv
        content_bytes = _canonical_json(hashable)
        digest = _content_hash(content_bytes)

        source_types = sorted({o.get("source_type", "") for o in clean_obs})

        manifest = BundleManifest(
            sweep_id=str(sweep_record.get("sweep_id", "")),
            sweep_started_at=str(sweep_record.get("started_at", "")),
            sweep_completed_at=str(sweep_record.get("completed_at", "")),
            observation_count=len(clean_obs),
            event_count=len(clean_events),
            source_types=source_types,
            content_hash=digest,
        )

        bundle: dict = {
            "manifest": asdict(manifest),
            "observations": clean_obs,
            "events": clean_events,
        }
        if clean_fv:
            bundle["feature_vectors"] = clean_fv

        size_kb = len(
            json.dumps(bundle, default=_serialize_default, separators=(",", ":")).encode()
        ) / 1024

        self.logger.info(
            "Bundle built: sweep=%s, %d obs, %d events, %.0f KB, hash=%s…",
            manifest.sweep_id,
            manifest.observation_count,
            manifest.event_count,
            size_kb,
            digest[:12],
        )

        return bundle

    # ------------------------------------------------------------------
    # Replay archive
    # ------------------------------------------------------------------

    def build_replay_archive(
        self,
        observations: list,
        events: list,
        historical_events: list,
        time_start: str,
        time_end: str,
        description: str = "",
    ) -> dict:
        """Build a replay archive spanning an arbitrary time range.

        Unlike sweep bundles (single sweep), replay archives cover a
        user-defined period and include historical reference events for
        context.

        Args:
            observations:      Observations within the time range.
            events:            Candidate events within the time range.
            historical_events: Historical reference events for context.
            time_start:        ISO-8601 start of the archive window.
            time_end:          ISO-8601 end of the archive window.
            description:       Free-text description of the archive purpose.

        Returns:
            Complete replay archive dict.
        """
        clean_obs = [_clean_observation(o) for o in observations]
        clean_events = [_clean_event(e) for e in events]
        clean_hist = [_clean_historical(h) for h in historical_events]

        content_bytes = _canonical_json({
            "observations": clean_obs,
            "events": clean_events,
            "historical": clean_hist,
        })
        digest = _content_hash(content_bytes)

        source_types = sorted({o.get("source_type", "") for o in clean_obs})

        return {
            "manifest": {
                "bundle_version": BUNDLE_VERSION,
                "system": SYSTEM_ID,
                "archive_type": "replay",
                "time_start": time_start,
                "time_end": time_end,
                "description": description,
                "observation_count": len(clean_obs),
                "event_count": len(clean_events),
                "historical_count": len(clean_hist),
                "source_types": source_types,
                "content_hash": digest,
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
            "observations": clean_obs,
            "events": clean_events,
            "historical_events": clean_hist,
        }

    # ------------------------------------------------------------------
    # Verification
    # ------------------------------------------------------------------

    def verify_bundle(self, bundle: dict) -> tuple[bool, str]:
        """Verify bundle integrity by recomputing the content hash.

        Reconstructs the same canonical JSON that was hashed at build time
        and compares the SHA-256 digest to the manifest's ``content_hash``.

        Returns:
            ``(is_valid, message)`` tuple.
        """
        manifest = bundle.get("manifest", {})
        expected = manifest.get("content_hash", "")

        if not expected:
            return False, "No content_hash in manifest"

        obs = bundle.get("observations", [])
        events = bundle.get("events", [])

        # Replay archives include historical events in the hash
        if "historical_events" in bundle:
            hashable = {
                "observations": obs,
                "events": events,
                "historical": bundle["historical_events"],
            }
        elif "feature_vectors" in bundle:
            hashable = {
                "observations": obs,
                "events": events,
                "feature_vectors": bundle["feature_vectors"],
            }
        else:
            hashable = {"observations": obs, "events": events}

        actual = _content_hash(_canonical_json(hashable))

        if actual == expected:
            return True, f"Integrity verified: {actual[:16]}…"

        return (
            False,
            f"INTEGRITY FAILURE: expected {expected[:16]}… got {actual[:16]}…",
        )

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    @staticmethod
    def serialize(bundle: dict) -> bytes:
        """Serialize a bundle to compact UTF-8 JSON bytes.

        This is the canonical on-wire / on-disk representation.
        """
        return json.dumps(
            bundle, default=_serialize_default, separators=(",", ":"),
        ).encode("utf-8")

    @staticmethod
    def deserialize(data: bytes) -> dict:
        """Deserialize bundle bytes back to a dict."""
        return json.loads(data)

    @staticmethod
    def filename(bundle: dict) -> str:
        """Generate a deterministic filename for a bundle.

        Format: ``sweep_{sweep_id}_{timestamp}.json``
        """
        manifest = bundle.get("manifest", {})
        sweep_id = manifest.get("sweep_id", "unknown")
        created = manifest.get("created_at", "")

        # Sanitise timestamp for filesystem safety
        ts_safe = created.replace(":", "").replace("+", "").replace("-", "")[:15]
        return f"sweep_{sweep_id}_{ts_safe}.json"
