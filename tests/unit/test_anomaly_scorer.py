"""Tests for the anomaly scorer (inference-time scoring)."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services.inference.scorer import (
    AnomalyScorer,
    _combine,
    _if_normalize,
    _svm_normalize,
)
from tests.fixtures.observations import make_acled_observation, make_firms_observation


class TestScorerLoadNoModels:
    def test_graceful_empty_dir(self, tmp_path):
        scorer = AnomalyScorer(models_dir=str(tmp_path), version="v0.1")
        scorer.load_models()
        assert scorer._loaded is True
        assert scorer._if_model is None
        assert scorer._autoencoder is None
        assert len(scorer._ocsvm) == 0

    def test_score_without_models(self, tmp_path):
        """Scoring without models should return combined_score ≈ 0."""
        scorer = AnomalyScorer(models_dir=str(tmp_path))
        scorer.load_models()
        obs = make_acled_observation()
        result = scorer.score_observation(obs)
        assert result["combined_score"] == 0.0
        assert result["is_anomaly"] is False


class TestScoreBatch:
    def test_batch_length(self, tmp_path):
        scorer = AnomalyScorer(models_dir=str(tmp_path))
        scorer.load_models()
        obs = [make_acled_observation() for _ in range(10)]
        results = scorer.score_batch(obs)
        assert len(results) == 10
        for r in results:
            assert "combined_score" in r
            assert "is_anomaly" in r


class TestCombineScores:
    def test_single_model(self):
        scores = {
            "isolation_forest": {"normalized_score": 0.8, "is_anomaly": True}
        }
        combined = _combine(scores)
        assert combined == pytest.approx(0.8, abs=0.01)

    def test_multi_model(self):
        scores = {
            "isolation_forest": {"normalized_score": 0.9},
            "ocsvm": {"normalized_score": 0.7},
        }
        combined = _combine(scores)
        # Weighted: (0.4*0.9 + 0.35*0.7) / (0.4+0.35) = 0.607 / 0.75 ≈ 0.81
        assert 0.7 < combined < 0.9

    def test_empty(self):
        assert _combine({}) == 0.0


class TestNormaliseFunctions:
    @pytest.mark.parametrize(
        "raw,expected_min,expected_max",
        [
            (-0.5, 0.9, 1.0),  # strong anomaly
            (0.0, 0.45, 0.55),  # borderline
            (0.5, 0.0, 0.1),  # clearly normal
        ],
    )
    def test_if_normalize(self, raw, expected_min, expected_max):
        result = _if_normalize(raw)
        assert expected_min <= result <= expected_max

    def test_svm_normalize_bounded(self):
        assert 0.0 <= _svm_normalize(-5.0) <= 1.0
        assert 0.0 <= _svm_normalize(5.0) <= 1.0


class TestScoresToEvents:
    def test_above_threshold(self, tmp_path):
        scorer = AnomalyScorer(models_dir=str(tmp_path))
        obs = [make_firms_observation()]
        scores = [{"combined_score": 0.8, "model_scores": {}, "is_anomaly": True, "model_version": "v0.1"}]
        events = scorer.scores_to_candidate_events(obs, scores, threshold=0.6)
        assert len(events) == 1
        assert events[0].confidence_score == 0.8

    def test_below_threshold(self, tmp_path):
        scorer = AnomalyScorer(models_dir=str(tmp_path))
        obs = [make_firms_observation()]
        scores = [{"combined_score": 0.3, "model_scores": {}, "is_anomaly": False, "model_version": "v0.1"}]
        events = scorer.scores_to_candidate_events(obs, scores, threshold=0.6)
        assert len(events) == 0

    @pytest.mark.parametrize(
        "score,expected_tier",
        [
            (0.9, "flash"),
            (0.75, "priority"),
            (0.65, "routine"),
        ],
    )
    def test_tier_assignment(self, score, expected_tier, tmp_path):
        scorer = AnomalyScorer(models_dir=str(tmp_path))
        obs = [make_acled_observation()]
        scores = [{"combined_score": score, "model_scores": {}, "is_anomaly": True, "model_version": "v0.1"}]
        events = scorer.scores_to_candidate_events(obs, scores, threshold=0.6)
        assert len(events) == 1
        assert events[0].alert_tier.value == expected_tier
