"""Autoencoder anomaly detection model.

Learns the "normal" distribution of sweep-level (or per-observation)
feature vectors.  Sweeps whose reconstruction error exceeds the
training-set 95th/99th percentile are flagged as anomalous.

Architecture is intentionally simple (dense layers + ReLU) so it can be
exported to ONNX and compiled for Hailo-8/10H edge inference.

Usage::

    trainer = AutoencoderTrainer()
    model, info = trainer.train(features, epochs=100, version="v0.1")
    onnx_path    = trainer.export_onnx(model, version="v0.1")
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader, TensorDataset

logger = logging.getLogger("autoencoder_training")


# ======================================================================
# Model
# ======================================================================


class AnomalyAutoencoder(nn.Module):
    """Simple feedforward autoencoder for anomaly detection.

    ::

        Encoder:  input_dim → 64 → 32 → latent_dim
        Decoder:  latent_dim → 32 → 64 → input_dim

    Anomaly score = per-sample MSE between input and reconstruction.
    """

    def __init__(self, input_dim: int, latent_dim: int = 16) -> None:
        super().__init__()
        self.input_dim = input_dim
        self.latent_dim = latent_dim

        self.encoder = nn.Sequential(
            nn.Linear(input_dim, 64),
            nn.ReLU(),
            nn.BatchNorm1d(64),
            nn.Linear(64, 32),
            nn.ReLU(),
            nn.BatchNorm1d(32),
            nn.Linear(32, latent_dim),
            nn.ReLU(),
        )

        self.decoder = nn.Sequential(
            nn.Linear(latent_dim, 32),
            nn.ReLU(),
            nn.BatchNorm1d(32),
            nn.Linear(32, 64),
            nn.ReLU(),
            nn.BatchNorm1d(64),
            nn.Linear(64, input_dim),
            # No activation — reconstruct in original scale
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.decoder(self.encoder(x))

    def encode(self, x: torch.Tensor) -> torch.Tensor:
        """Return the latent representation."""
        return self.encoder(x)

    def reconstruction_error(self, x: torch.Tensor) -> torch.Tensor:
        """Per-sample reconstruction MSE."""
        x_hat = self.forward(x)
        return torch.mean((x - x_hat) ** 2, dim=1)


# ======================================================================
# Trainer
# ======================================================================


class AutoencoderTrainer:
    """Train, evaluate, and export the anomaly autoencoder."""

    def __init__(self, models_dir: str = "models/anomaly") -> None:
        self.models_dir = Path(models_dir)
        self.models_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Training
    # ------------------------------------------------------------------

    def train(
        self,
        features: np.ndarray,
        *,
        latent_dim: int = 16,
        epochs: int = 100,
        batch_size: int = 256,
        learning_rate: float = 1e-3,
        validation_split: float = 0.15,
        version: str = "v0.1",
    ) -> tuple[AnomalyAutoencoder, dict]:
        """Train autoencoder on normalised feature vectors.

        Args:
            features: ``(N, D)`` float array. NaN replaced with 0.

        Returns:
            ``(trained_model, training_info_dict)``
        """
        logger.info(
            "Training autoencoder: %d samples, %d features",
            features.shape[0],
            features.shape[1],
        )

        clean = np.nan_to_num(features, nan=0.0).astype(np.float32)

        # Train / validation split
        n = len(clean)
        n_val = max(int(n * validation_split), 1)
        idx = np.random.RandomState(42).permutation(n)
        train_data = clean[idx[n_val:]]
        val_data = clean[idx[:n_val]]

        train_loader = DataLoader(
            TensorDataset(
                torch.from_numpy(train_data), torch.from_numpy(train_data)
            ),
            batch_size=batch_size,
            shuffle=True,
        )
        val_tensor = torch.from_numpy(val_data)

        # Build model
        input_dim = features.shape[1]
        model = AnomalyAutoencoder(input_dim=input_dim, latent_dim=latent_dim)

        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        model = model.to(device)
        logger.info("Device: %s", device)

        optimizer = optim.Adam(model.parameters(), lr=learning_rate)
        scheduler = optim.lr_scheduler.ReduceLROnPlateau(
            optimizer, patience=10, factor=0.5
        )
        criterion = nn.MSELoss()

        # Training loop
        history: dict[str, list[float]] = {"train_loss": [], "val_loss": []}
        best_val_loss = float("inf")
        best_state: dict | None = None

        for epoch in range(epochs):
            # --- Train ---
            model.train()
            epoch_loss = 0.0
            n_batches = 0

            for (batch_x, _) in train_loader:
                batch_x = batch_x.to(device)
                optimizer.zero_grad()
                loss = criterion(model(batch_x), batch_x)
                loss.backward()
                optimizer.step()
                epoch_loss += loss.item()
                n_batches += 1

            avg_train = epoch_loss / max(n_batches, 1)

            # --- Validate ---
            model.eval()
            with torch.no_grad():
                val_out = model(val_tensor.to(device))
                val_loss = criterion(val_out, val_tensor.to(device)).item()

            history["train_loss"].append(avg_train)
            history["val_loss"].append(val_loss)
            scheduler.step(val_loss)

            if val_loss < best_val_loss:
                best_val_loss = val_loss
                best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}

            if (epoch + 1) % 10 == 0:
                logger.info(
                    "  Epoch %d/%d: train=%.6f  val=%.6f",
                    epoch + 1,
                    epochs,
                    avg_train,
                    val_loss,
                )

        # Restore best checkpoint
        if best_state is not None:
            model.load_state_dict(best_state)
            model = model.to(device)

        # Anomaly thresholds from validation errors
        model.eval()
        with torch.no_grad():
            val_errors = (
                model.reconstruction_error(val_tensor.to(device)).cpu().numpy()
            )

        threshold_p95 = float(np.percentile(val_errors, 95))
        threshold_p99 = float(np.percentile(val_errors, 99))

        # Persist
        model_id = f"autoencoder_{version}"
        model_path = self.models_dir / f"{model_id}.pt"
        torch.save(
            {
                "model_state_dict": model.cpu().state_dict(),
                "input_dim": input_dim,
                "latent_dim": latent_dim,
                "threshold_p95": threshold_p95,
                "threshold_p99": threshold_p99,
            },
            model_path,
        )

        training_info = {
            "model_id": model_id,
            "model_type": "autoencoder",
            "version": version,
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "training_samples": len(train_data),
            "validation_samples": len(val_data),
            "input_dim": input_dim,
            "latent_dim": latent_dim,
            "epochs": epochs,
            "batch_size": batch_size,
            "learning_rate": learning_rate,
            "best_val_loss": round(best_val_loss, 6),
            "threshold_p95": round(threshold_p95, 6),
            "threshold_p99": round(threshold_p99, 6),
            "final_train_loss": round(history["train_loss"][-1], 6),
            "device": str(device),
        }

        meta_path = self.models_dir / f"{model_id}_metadata.json"
        with open(meta_path, "w") as f:
            json.dump(training_info, f, indent=2)

        logger.info(
            "Autoencoder saved: %s (val_loss=%.6f, p95=%.6f)",
            model_path,
            best_val_loss,
            threshold_p95,
        )
        return model, training_info

    # ------------------------------------------------------------------
    # ONNX export
    # ------------------------------------------------------------------

    def export_onnx(
        self, model: AnomalyAutoencoder, version: str = "v0.1"
    ) -> Path:
        """Export to ONNX for Hailo / onnxruntime deployment.

        The exported model accepts ``(batch, input_dim)`` and outputs
        ``(batch, input_dim)`` (the reconstruction). Anomaly score is
        computed at inference time as MSE between input and output.
        """
        model.eval()
        model = model.cpu()

        dummy = torch.randn(1, model.input_dim)
        onnx_path = self.models_dir / f"autoencoder_{version}.onnx"

        torch.onnx.export(
            model,
            dummy,
            str(onnx_path),
            export_params=True,
            opset_version=13,
            do_constant_folding=True,
            input_names=["features"],
            output_names=["reconstruction"],
            dynamic_axes={
                "features": {0: "batch_size"},
                "reconstruction": {0: "batch_size"},
            },
        )

        logger.info("ONNX exported: %s", onnx_path)
        return onnx_path

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def load_model(self, version: str = "v0.1") -> AnomalyAutoencoder:
        """Load a trained autoencoder from disk."""
        model_id = f"autoencoder_{version}"
        checkpoint = torch.load(
            self.models_dir / f"{model_id}.pt",
            map_location="cpu",
            weights_only=False,
        )

        model = AnomalyAutoencoder(
            input_dim=checkpoint["input_dim"],
            latent_dim=checkpoint["latent_dim"],
        )
        model.load_state_dict(checkpoint["model_state_dict"])
        model.eval()

        logger.info(
            "Loaded autoencoder %s (p95=%.6f, p99=%.6f)",
            model_id,
            checkpoint["threshold_p95"],
            checkpoint["threshold_p99"],
        )
        return model

    def load_thresholds(self, version: str = "v0.1") -> dict[str, float]:
        """Load anomaly thresholds without loading the full model."""
        model_id = f"autoencoder_{version}"
        checkpoint = torch.load(
            self.models_dir / f"{model_id}.pt",
            map_location="cpu",
            weights_only=False,
        )
        return {
            "p95": checkpoint["threshold_p95"],
            "p99": checkpoint["threshold_p99"],
        }
