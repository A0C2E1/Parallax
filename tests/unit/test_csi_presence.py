"""Tests for the Tier 1 CSI presence detection model."""

from __future__ import annotations

import numpy as np
import pytest

from services.inference.training.csi_presence import PresenceModelTrainer, PresenceCNN


def _synthetic_data(n_per_class: int = 100, dim: int = 72):
    """Generate synthetic CSI features: low-variance=empty, high-variance=present."""
    rng = np.random.RandomState(42)
    empty = rng.randn(n_per_class, dim).astype(np.float32) * 0.1
    present = rng.randn(n_per_class, dim).astype(np.float32) * 0.1
    # The temporal-variance feature (index ~24) is the key differentiator
    present[:, 24] += 5.0  # boost mean_temporal_variance
    present[:, 25] += 3.0

    features = np.concatenate([empty, present])
    labels = np.concatenate([np.zeros(n_per_class), np.ones(n_per_class)])
    return features, labels


class TestSVMPresence:
    def test_train_synthetic(self, tmp_path):
        trainer = PresenceModelTrainer(models_dir=str(tmp_path))
        features, labels = _synthetic_data()
        result = trainer.train_svm(features, labels, version="test")

        assert result["train_accuracy"] > 0.80
        assert result["cv_f1_mean"] > 0.70
        assert (tmp_path / "csi_presence_svm_test.joblib").exists()


class TestCNNPresence:
    def test_train_synthetic(self, tmp_path):
        trainer = PresenceModelTrainer(models_dir=str(tmp_path))
        features, labels = _synthetic_data(n_per_class=150)
        result = trainer.train_cnn(
            features, labels, epochs=10, version="test"
        )

        assert result["best_val_f1"] > 0.0
        assert (tmp_path / "csi_presence_cnn_test.pt").exists()

    def test_onnx_export(self, tmp_path):
        trainer = PresenceModelTrainer(models_dir=str(tmp_path))
        features, labels = _synthetic_data(n_per_class=150)
        trainer.train_cnn(features, labels, epochs=5, version="test")

        onnx_path = tmp_path / "csi_presence_cnn_test.onnx"
        assert onnx_path.exists()

    def test_forward_pass(self):
        import torch

        model = PresenceCNN(input_dim=72)
        x = torch.randn(5, 72)
        out = model(x)
        assert out.shape == (5,)
        assert torch.all(out >= 0) and torch.all(out <= 1)
