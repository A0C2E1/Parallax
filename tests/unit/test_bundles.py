"""Tests for the observation bundle format and BundleBuilder."""

from __future__ import annotations

import copy
from uuid import uuid4

import pytest

from services.archival.bundles import (
    BUNDLE_VERSION,
    SYSTEM_ID,
    BundleBuilder,
    _clean_event,
    _clean_observation,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _sample_obs(n: int = 10) -> list[dict]:
    return [
        {
            "observation_id": str(uuid4()),
            "source_type": "api_acled" if i % 2 == 0 else "api_firms",
            "source_name": "acled" if i % 2 == 0 else "firms",
            "timestamp_start": f"2024-06-15T{10 + i}:00:00Z",
            "timestamp_end": None,
            "lat": 50.0 + i * 0.01,
            "lon": 30.0,
            "altitude_m": None,
            "signal_summary": {"event_type": "Battles"} if i % 2 == 0 else {"frp": 100.0},
            "confidence_raw": 0.8,
            "sweep_id": "sweep-test",
        }
        for i in range(n)
    ]


def _sample_events(n: int = 2) -> list[dict]:
    return [
        {
            "event_id": str(uuid4()),
            "event_type_candidate": "correlation",
            "alert_tier": "priority",
            "time_window_start": "2024-06-15T10:00:00Z",
            "time_window_end": "2024-06-15T12:00:00Z",
            "lat": 50.05,
            "lon": 30.0,
            "confidence_score": 0.78,
            "source_count": 3,
            "domain_count": 2,
            "explanation_summary": "Test event",
            "model_version": "v0.1",
        }
        for _ in range(n)
    ]


def _sample_historical(n: int = 1) -> list[dict]:
    return [
        {
            "reference_event_id": str(uuid4()),
            "event_label": "Historical test",
            "event_class": "missile_impact",
            "datetime": "2024-01-01T00:00:00Z",
            "lat": 50.0,
            "lon": 30.0,
            "source_provenance": "test_provenance",
        }
        for _ in range(n)
    ]


SWEEP = {
    "sweep_id": "sweep-test-001",
    "started_at": "2024-06-15T10:00:00Z",
    "completed_at": "2024-06-15T10:01:30Z",
}


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestBuildSweepBundle:

    def test_build_sweep_bundle(self):
        builder = BundleBuilder()
        bundle = builder.build_sweep_bundle(SWEEP, _sample_obs(10), _sample_events(2))

        assert "manifest" in bundle
        assert "observations" in bundle
        assert "events" in bundle
        assert len(bundle["observations"]) == 10
        assert len(bundle["events"]) == 2

    def test_bundle_manifest(self):
        builder = BundleBuilder()
        bundle = builder.build_sweep_bundle(SWEEP, _sample_obs(5), _sample_events(1))
        m = bundle["manifest"]

        assert m["bundle_version"] == BUNDLE_VERSION
        assert m["system"] == SYSTEM_ID
        assert m["sweep_id"] == "sweep-test-001"
        assert m["observation_count"] == 5
        assert m["event_count"] == 1
        assert len(m["content_hash"]) == 64  # SHA-256 hex
        assert m["created_at"]  # non-empty
        assert isinstance(m["source_types"], list)
        assert "api_acled" in m["source_types"]


class TestContentHash:

    def test_content_hash_deterministic(self):
        builder = BundleBuilder()
        obs = _sample_obs(5)
        evts = _sample_events(1)

        b1 = builder.build_sweep_bundle(SWEEP, obs, evts)
        b2 = builder.build_sweep_bundle(SWEEP, obs, evts)

        assert b1["manifest"]["content_hash"] == b2["manifest"]["content_hash"]

    def test_content_hash_changes(self):
        builder = BundleBuilder()
        obs = _sample_obs(5)
        evts = _sample_events(1)

        b1 = builder.build_sweep_bundle(SWEEP, obs, evts)

        modified_obs = copy.deepcopy(obs)
        modified_obs[0]["lat"] = 99.99

        b2 = builder.build_sweep_bundle(SWEEP, modified_obs, evts)

        assert b1["manifest"]["content_hash"] != b2["manifest"]["content_hash"]


class TestVerification:

    def test_verify_bundle_valid(self):
        builder = BundleBuilder()
        bundle = builder.build_sweep_bundle(SWEEP, _sample_obs(5), _sample_events(1))

        valid, msg = builder.verify_bundle(bundle)
        assert valid is True
        assert "verified" in msg.lower() or "Integrity" in msg

    def test_verify_bundle_tampered(self):
        builder = BundleBuilder()
        bundle = builder.build_sweep_bundle(SWEEP, _sample_obs(5), _sample_events(1))

        bundle["observations"][0]["lat"] = 99.99

        valid, msg = builder.verify_bundle(bundle)
        assert valid is False
        assert "FAILURE" in msg or "failure" in msg.lower()

    def test_verify_no_hash(self):
        builder = BundleBuilder()
        bundle = {"manifest": {}, "observations": [], "events": []}

        valid, msg = builder.verify_bundle(bundle)
        assert valid is False


class TestReplayArchive:

    def test_replay_archive(self):
        builder = BundleBuilder()
        archive = builder.build_replay_archive(
            observations=_sample_obs(3),
            events=_sample_events(1),
            historical_events=_sample_historical(2),
            time_start="2024-06-01T00:00:00Z",
            time_end="2024-06-30T23:59:59Z",
            description="June analysis",
        )

        assert archive["manifest"]["archive_type"] == "replay"
        assert archive["manifest"]["observation_count"] == 3
        assert archive["manifest"]["event_count"] == 1
        assert archive["manifest"]["historical_count"] == 2
        assert archive["manifest"]["description"] == "June analysis"
        assert "historical_events" in archive
        assert len(archive["historical_events"]) == 2

        # Verify passes
        valid, _ = builder.verify_bundle(archive)
        assert valid is True


class TestCleaning:

    def test_clean_observation(self):
        raw = {
            "observation_id": uuid4(),
            "source_type": "api_acled",
            "source_name": "acled",
            "timestamp_start": "2024-06-15T10:00:00Z",
            "lat": 50.0,
            "lon": 30.0,
            "ingested_at": "should-be-stripped",
            "metadata": {"internal": True},
            "_sa_instance_state": "orm-internal",
        }
        cleaned = _clean_observation(raw)

        assert isinstance(cleaned["observation_id"], str)
        assert cleaned["source_type"] == "api_acled"
        assert "ingested_at" not in cleaned
        assert "metadata" not in cleaned
        assert "_sa_instance_state" not in cleaned

    def test_clean_event(self):
        raw = {
            "event_id": uuid4(),
            "event_type_candidate": "test",
            "alert_tier": "flash",
            "time_window_start": "2024-06-15T10:00:00Z",
            "time_window_end": "2024-06-15T12:00:00Z",
            "confidence_score": 0.9,
            "status": "tentative",  # should not appear in output
        }
        cleaned = _clean_event(raw)

        assert isinstance(cleaned["event_id"], str)
        assert cleaned["alert_tier"] == "flash"
        assert "status" not in cleaned


class TestSerialisation:

    def test_serialize_deserialize(self):
        builder = BundleBuilder()
        bundle = builder.build_sweep_bundle(SWEEP, _sample_obs(3), _sample_events(1))

        data = BundleBuilder.serialize(bundle)
        assert isinstance(data, bytes)

        restored = BundleBuilder.deserialize(data)
        assert restored["manifest"]["sweep_id"] == bundle["manifest"]["sweep_id"]
        assert len(restored["observations"]) == 3
