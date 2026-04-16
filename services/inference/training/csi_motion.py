"""Tier 2: WiFi CSI Motion Anomaly Detection.

One-class autoencoder trained on "normal" CSI patterns (empty room or
typical occupancy). Detects deviations — unusual presence, abnormal
speed, or patterns outside the learned normal distribution — via high
reconstruction error.

Distinct from Tier 1 (presence detection): Tier 2 flags *anomalous*
motion even when presence is expected. A typical walk-through is not
anomalous; running, unusual paths, or presence at unexpected times is.

Training data: temporal + correlation feature windows from sessions
labeled ``empty`` or ``present_static`` (the "normal" baseline).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import joblib
import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim
from sklearn.preprocessing import StandardScaler
from torch.utils.data import DataLoader, TensorDataset

logger = logging.getLogger("csi_motion_training")


# ======================================================================
# Model
# ======================================================================


class MotionAnomalyAutoencoder(nn.Module):
    """Autoencoder for CSI motion anomaly detection.

    ``input_dim → 32 → 16 → latent → 16 → 32 → input_dim``

    At inference: ``reconstruction_error > threshold`` → anomalous.
    """

    def __init__(self, input_dim: int, latent_dim: int = 8) -> None:
        super().__init__()
        self.input_dim = input_dim
        self.latent_dim = latent_dim

        self.encoder = nn.Sequential(
            nn.Linear(input_dim, 32),
            nn.ReLU(),
            nn.BatchNorm1d(32),
            nn.Linear(32, 16),
            nn.ReLU(),
            nn.Linear(16, latent_dim),
        )
        self.decoder = nn.Sequential(
            nn.Linear(latent_dim, 16),
            nn.ReLU(),
            nn.Linear(16, 32),
            nn.ReLU(),
            nn.BatchNorm1d(32),
            nn.Linear(32, input_dim),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.decoder(self.encoder(x))

    def reconstruction_error(self, x: torch.Tensor) -> torch.Tensor:
        """Per-sample MSE."""
        return torch.mean((x - self.forward(x)) ** 2, dim=1)


# ======================================================================
# Trainer
# ======================================================================


class MotionAnomalyTrainer:
    """Train, export, and load the Tier 2 motion anomaly model."""

    def __init__(self, models_dir: str = "models/csi") -> None:
        self.models_dir = Path(models_dir)
        self.models_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Training
    # ------------------------------------------------------------------

    def train(
        self,
        normal_features: np.ndarray,
        *,
        latent_dim: int = 8,
        epochs: int = 80,
        batch_size: int = 128,
        learning_rate: float = 1e-3,
        version: str = "v0.1",
    ) -> dict:
        """Train on NORMAL data only. Anomalies = high reconstruction error.

        Args:
            normal_features: ``(N, D)`` feature array from normal sessions.
        """
        logger.info(
            "Training motion anomaly AE: %d × %d",
            normal_features.shape[0],
            normal_features.shape[1],
        )

        scaler = StandardScaler()
        scaled = scaler.fit_transform(
            np.nan_to_num(normal_features, nan=0.0)
        ).astype(np.float32)

        # Split
        n = len(scaled)
        n_val = max(int(n * 0.15), 1)
        idx = np.random.RandomState(42).permutation(n)
        trn = scaled[idx[n_val:]]
        val = scaled[idx[:n_val]]

        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        model = MotionAnomalyAutoencoder(
            input_dim=scaled.shape[1], latent_dim=latent_dim
        ).to(device)

        optimizer = optim.Adam(model.parameters(), lr=learning_rate)
        criterion = nn.MSELoss()
        loader = DataLoader(
            TensorDataset(torch.from_numpy(trn), torch.from_numpy(trn)),
            batch_size=batch_size,
            shuffle=True,
        )
        val_t = torch.from_numpy(val).to(device)

        best_val = float("inf")
        best_state: dict | None = None

        for epoch in range(epochs):
            model.train()
            for (bx, _) in loader:
                bx = bx.to(device)
                optimizer.zero_grad()
                criterion(model(bx), bx).backward()
                optimizer.step()

            model.eval()
            with torch.no_grad():
                vl = criterion(model(val_t), val_t).item()

            if vl < best_val:
                best_val = vl
                best_state = {
                    k: v.cpu().clone() for k, v in model.state_dict().items()
                }

            if (epoch + 1) % 20 == 0:
                logger.info("  Epoch %d/%d: val_loss=%.6f", epoch + 1, epochs, vl)

        if best_state is not None:
            model.load_state_dict(best_state)
            model = model.to(device)

        # Thresholds from validation errors
        model.eval()
        with torch.no_grad():
            errs = model.reconstruction_error(val_t).cpu().numpy()

        p90 = float(np.percentile(errs, 90))
        p95 = float(np.percentile(errs, 95))
        p99 = float(np.percentile(errs, 99))

        # Save
        model_id = f"csi_motion_ae_{version}"
        model.cpu()

        torch.save(
            {
                "model_state_dict": model.state_dict(),
                "input_dim": scaled.shape[1],
                "latent_dim": latent_dim,
                "threshold_p90": p90,
                "threshold_p95": p95,
                "threshold_p99": p99,
            },
            self.models_dir / f"{model_id}.pt",
        )
        joblib.dump(scaler, self.models_dir / f"{model_id}_scaler.joblib")

        # ONNX
        model.eval()
        onnx_path = self.models_dir / f"{model_id}.onnx"
        torch.onnx.export(
            model,
            torch.randn(1, scaled.shape[1]),
            str(onnx_path),
            opset_version=13,
            input_names=["features"],
            output_names=["reconstruction"],
            dynamic_axes={
                "features": {0: "batch"},
                "reconstruction": {0: "batch"},
            },
        )

        result = {
            "model_id": model_id,
            "model_type": "motion_anomaly_autoencoder",
            "version": version,
            "training_samples": len(trn),
            "val_samples": len(val),
            "input_dim": int(scaled.shape[1]),
            "latent_dim": latent_dim,
            "best_val_loss": round(best_val, 6),
            "threshold_p90": round(p90, 6),
            "threshold_p95": round(p95, 6),
            "threshold_p99": round(p99, 6),
            "onnx_path": str(onnx_path),
        }

        with open(self.models_dir / f"{model_id}_metadata.json", "w") as f:
            json.dump(result, f, indent=2, default=str)

        logger.info(
            "Saved %s. p90=%.4f p95=%.4f p99=%.4f",
            model_id,
            p90,
            p95,
            p99,
        )
        return result

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def load_model(
        self, version: str = "v0.1"
    ) -> tuple[MotionAnomalyAutoencoder, StandardScaler, dict[str, float]]:
        """Load model, scaler, and thresholds."""
        model_id = f"csi_motion_ae_{version}"
        ckpt = torch.load(
            self.models_dir / f"{model_id}.pt",
            map_location="cpu",
            weights_only=False,
        )

        model = MotionAnomalyAutoencoder(
            input_dim=ckpt["input_dim"], latent_dim=ckpt["latent_dim"]
        )
        model.load_state_dict(ckpt["model_state_dict"])
        model.eval()

        scaler = joblib.load(self.models_dir / f"{model_id}_scaler.joblib")

        thresholds = {
            "p90": ckpt["threshold_p90"],
            "p95": ckpt["threshold_p95"],
            "p99": ckpt["threshold_p99"],
        }

        return model, scaler, thresholds
