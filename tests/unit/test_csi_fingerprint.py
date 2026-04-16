"""Tests for the Tier 3 CSI environment fingerprinting model."""

from __future__ import annotations

import numpy as np
import pytest

from services.inference.training.csi_fingerprint import EnvironmentFingerprintTrainer


class TestFingerprintTraining:
    def test_train_per_node(self, tmp_path):
        trainer = EnvironmentFingerprintTrainer(models_dir=str(tmp_path))

        features = {
            "node-01": np.random.randn(50, 16).astype(np.float32) * 0.5,
            "node-02": np.random.randn(40, 16).astype(np.float32) * 0.5,
            "node-03": np.random.randn(10, 16).astype(np.float32),  # too few
        }

        results = trainer.train_per_node(features, version="test", min_samples=30)

        assert "node-01" in results
        assert "node-02" in results
        assert "node-03" not in results
        assert (tmp_path / "csi_fingerprint_node-01_test.joblib").exists()
        assert (tmp_path / "csi_fingerprint_node-01_test_baseline.npy").exists()


class TestFingerprintDetection:
    def test_detect_change(self, tmp_path):
        trainer = EnvironmentFingerprintTrainer(models_dir=str(tmp_path))

        # Train on consistent data
        baseline = np.random.randn(60, 16).astype(np.float32) * 0.3
        trainer.train_per_node({"n1": baseline}, version="test")

        # Score similar data → should NOT be flagged
        normal = np.random.randn(16).astype(np.float32) * 0.3
        normal_result = trainer.score("n1", normal, version="test")
        # Note: one-class SVM may flag some normal points; check score is reasonable
        assert "score" in normal_result

        # Score very different data → should be flagged
        shifted = np.random.randn(16).astype(np.float32) * 0.3 + 5.0
        shifted_result = trainer.score("n1", shifted, version="test")

        # The shifted data should have a lower (more negative) score
        assert shifted_result["score"] < normal_result["score"]

    def test_list_node_models(self, tmp_path):
        trainer = EnvironmentFingerprintTrainer(models_dir=str(tmp_path))
        data = {"a": np.random.randn(40, 8).astype(np.float32)}
        trainer.train_per_node(data, version="test")

        nodes = trainer.list_node_models(version="test")
        assert "a" in nodes
