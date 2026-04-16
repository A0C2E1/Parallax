"""Tests for the CSI intelligence scorer (all three tiers)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import numpy as np
import pytest

from services.inference.csi_scorer import CSIScorer
from services.shared.schemas import ObservationRead, SourceType


def _make_csi_obs(node_id: str = "test-01") -> ObservationRead:
    return ObservationRead(
        observation_id=uuid4(),
        source_type=SourceType.WIFI_CSI,
        source_name=f"esp32_csi_{node_id}",
        timestamp_start=datetime.now(timezone.utc),
        signal_summary={
            "node_id": node_id,
            "num_subcarriers": 16,
            "mean_amplitude": 20.0,
            "rssi": -45,
            "noise_floor": -90,
        },
        confidence_raw=0.7,
        ingested_at=datetime.now(timezone.utc),
    )


class TestScorerNoModels:
    def test_graceful_empty_dir(self, tmp_path):
        scorer = CSIScorer(models_dir=str(tmp_path))
        scorer.load_models()
        assert scorer._loaded is True
        assert scorer._presence_model is None
        assert scorer._motion_model is None

    def test_score_without_models(self, tmp_path):
        scorer = CSIScorer(models_dir=str(tmp_path))
        scorer.load_models()
        obs = _make_csi_obs()
        result = scorer.score_observation(obs)
        assert "node_id" in result
        assert result["presence"]["available"] is False


class TestScorerBufferManagement:
    def test_buffer_capped(self, tmp_path):
        scorer = CSIScorer(models_dir=str(tmp_path), buffer_size=20)
        scorer.load_models()

        for i in range(100):
            scorer.score_observation(_make_csi_obs("node-A"))

        assert len(scorer._buffers["node-A"]) <= 20


class TestScoreToEvents:
    def test_presence_event(self, tmp_path):
        scorer = CSIScorer(models_dir=str(tmp_path))
        obs = _make_csi_obs()

        scores = {
            "node_id": "test-01",
            "presence": {"available": True, "present": True, "probability": 0.9},
        }

        events = scorer.score_to_events(obs, scores)
        assert len(events) == 1
        assert events[0].event_type_candidate == "csi_presence_detected"
        assert events[0].confidence_score == 0.9

    def test_motion_anomaly_event(self, tmp_path):
        scorer = CSIScorer(models_dir=str(tmp_path))
        scorer._motion_thresholds = {"p90": 0.01, "p95": 0.05, "p99": 0.1}
        obs = _make_csi_obs()

        scores = {
            "node_id": "test-01",
            "presence": {"available": False},
            "motion_anomaly": {
                "available": True,
                "is_anomalous": True,
                "is_extreme": True,
                "reconstruction_error": 0.15,
            },
        }

        events = scorer.score_to_events(obs, scores)
        assert len(events) == 1
        assert events[0].event_type_candidate == "csi_motion_anomaly"
        assert events[0].alert_tier.value == "flash"

    def test_no_events_below_threshold(self, tmp_path):
        scorer = CSIScorer(models_dir=str(tmp_path))
        obs = _make_csi_obs()

        scores = {
            "node_id": "test-01",
            "presence": {"available": True, "present": False, "probability": 0.2},
        }

        assert scorer.score_to_events(obs, scores) == []
