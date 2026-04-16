"""Tests for the Tier 2 CSI motion anomaly model."""

from __future__ import annotations

import numpy as np
import pytest

from services.inference.training.csi_motion import MotionAnomalyTrainer


class TestMotionAE:
    def test_train(self, tmp_path):
        trainer = MotionAnomalyTrainer(models_dir=str(tmp_path))
        normal = np.random.randn(200, 32).astype(np.float32) * 0.5
        result = trainer.train(normal, epochs=10, version="test")

        assert result["best_val_loss"] > 0
        assert result["threshold_p95"] > 0
        assert (tmp_path / "csi_motion_ae_test.pt").exists()
        assert (tmp_path / "csi_motion_ae_test.onnx").exists()

    def test_normal_low_error(self, tmp_path):
        import torch
        from services.inference.training.csi_motion import MotionAnomalyAutoencoder

        trainer = MotionAnomalyTrainer(models_dir=str(tmp_path))
        normal = np.random.randn(200, 20).astype(np.float32) * 0.5
        result = trainer.train(normal, epochs=20, version="test")

        model, scaler, thresholds = trainer.load_model("test")

        # Score normal-like data → error should generally be below p95
        test_normal = np.random.randn(10, 20).astype(np.float32) * 0.5
        scaled = scaler.transform(test_normal).astype(np.float32)
        with torch.no_grad():
            errors = model.reconstruction_error(torch.from_numpy(scaled)).numpy()

        # Most should be below p95 (some may exceed due to random sampling)
        below_p95 = np.sum(errors < thresholds["p95"])
        assert below_p95 >= 5  # at least half

    def test_anomalous_high_error(self, tmp_path):
        import torch

        trainer = MotionAnomalyTrainer(models_dir=str(tmp_path))
        normal = np.random.randn(200, 20).astype(np.float32) * 0.5
        trainer.train(normal, epochs=20, version="test")

        model, scaler, thresholds = trainer.load_model("test")

        # Score very different data → error should be high
        anomalous = np.random.randn(10, 20).astype(np.float32) * 10.0 + 5.0
        scaled = scaler.transform(anomalous).astype(np.float32)
        with torch.no_grad():
            errors = model.reconstruction_error(torch.from_numpy(scaled)).numpy()

        # Most should exceed p95
        above_p95 = np.sum(errors > thresholds["p95"])
        assert above_p95 >= 5
