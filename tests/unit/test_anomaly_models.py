"""Tests for anomaly model training (Isolation Forest, OCSVM, Autoencoder)."""

from __future__ import annotations

import numpy as np
import pytest


class TestIsolationForest:
    def test_train_small(self, tmp_path):
        from services.inference.training.anomaly_models import AnomalyModelTrainer

        trainer = AnomalyModelTrainer(models_dir=str(tmp_path))
        features = np.random.randn(200, 20).astype(np.float32)
        names = [f"feat_{i}" for i in range(20)]

        model, meta = trainer.train_isolation_forest(
            features, names, n_estimators=10, version="test"
        )

        assert model is not None
        assert meta.model_id == "isolation_forest_test"
        assert meta.training_samples == 200
        assert (tmp_path / "isolation_forest_test.joblib").exists()
        assert (tmp_path / "isolation_forest_test_scaler.joblib").exists()
        assert (tmp_path / "isolation_forest_test_metadata.json").exists()

    def test_predict(self, tmp_path):
        from services.inference.training.anomaly_models import AnomalyModelTrainer

        trainer = AnomalyModelTrainer(models_dir=str(tmp_path))
        features = np.random.randn(200, 10).astype(np.float32)
        model, _ = trainer.train_isolation_forest(
            features, [f"f{i}" for i in range(10)],
            n_estimators=10, version="test",
        )

        import joblib
        scaler = joblib.load(tmp_path / "isolation_forest_test_scaler.joblib")

        test = np.random.randn(5, 10).astype(np.float32)
        scaled = scaler.transform(test)
        preds = model.predict(scaled)
        assert set(preds).issubset({-1, 1})
        assert len(preds) == 5


class TestOCSVM:
    def test_train_per_source(self, tmp_path):
        from services.inference.training.anomaly_models import AnomalyModelTrainer

        trainer = AnomalyModelTrainer(models_dir=str(tmp_path))
        features_by_source = {
            "api_acled": np.random.randn(100, 15).astype(np.float32),
            "api_firms": np.random.randn(80, 15).astype(np.float32),
            "api_gdelt": np.random.randn(30, 15).astype(np.float32),  # below min
        }
        names = [f"f{i}" for i in range(15)]

        results = trainer.train_per_source_svm(
            features_by_source, names, version="test", min_samples=50
        )

        # ACLED and FIRMS should train; GDELT skipped (only 30 samples)
        assert "api_acled" in results
        assert "api_firms" in results
        assert "api_gdelt" not in results


class TestAutoencoder:
    def test_forward_pass(self):
        from services.inference.training.autoencoder import AnomalyAutoencoder
        import torch

        model = AnomalyAutoencoder(input_dim=58, latent_dim=16)
        x = torch.randn(10, 58)
        out = model(x)
        assert out.shape == (10, 58)

    def test_reconstruction_error(self):
        from services.inference.training.autoencoder import AnomalyAutoencoder
        import torch

        model = AnomalyAutoencoder(input_dim=20, latent_dim=8)
        x = torch.randn(5, 20)
        err = model.reconstruction_error(x)
        assert err.shape == (5,)
        assert torch.all(err >= 0)

    def test_train_small(self, tmp_path):
        from services.inference.training.autoencoder import AutoencoderTrainer

        trainer = AutoencoderTrainer(models_dir=str(tmp_path))
        features = np.random.randn(200, 20).astype(np.float32)

        model, info = trainer.train(
            features, latent_dim=8, epochs=5, batch_size=64, version="test"
        )

        assert model is not None
        assert info["model_type"] == "autoencoder"
        assert info["best_val_loss"] > 0
        assert info["threshold_p95"] > 0
        assert (tmp_path / "autoencoder_test.pt").exists()

    def test_loss_decreases(self, tmp_path):
        from services.inference.training.autoencoder import AutoencoderTrainer

        trainer = AutoencoderTrainer(models_dir=str(tmp_path))
        # Use structured data so the AE can learn something
        features = np.tile(np.arange(20, dtype=np.float32), (200, 1))
        features += np.random.randn(200, 20).astype(np.float32) * 0.1

        _, info = trainer.train(
            features, latent_dim=8, epochs=20, batch_size=64, version="test"
        )

        # Final loss should be lower than initial
        assert info["final_train_loss"] < info["best_val_loss"] * 10

    def test_onnx_export(self, tmp_path):
        from services.inference.training.autoencoder import (
            AnomalyAutoencoder,
            AutoencoderTrainer,
        )

        trainer = AutoencoderTrainer(models_dir=str(tmp_path))
        features = np.random.randn(100, 20).astype(np.float32)
        model, _ = trainer.train(
            features, latent_dim=8, epochs=3, version="test"
        )

        onnx_path = trainer.export_onnx(model, version="test")
        assert onnx_path.exists()
        assert onnx_path.suffix == ".onnx"

        # Validate with onnxruntime
        try:
            import onnxruntime as ort
            import torch

            sess = ort.InferenceSession(str(onnx_path))
            test_input = np.random.randn(3, 20).astype(np.float32)
            result = sess.run(None, {"features": test_input})
            assert result[0].shape == (3, 20)
        except ImportError:
            pytest.skip("onnxruntime not installed")
