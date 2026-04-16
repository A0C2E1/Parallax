"""Tier 1: WiFi CSI Presence Detection Model.

Binary classifier — **present (1)** vs **absent (0)** — based on the
72-feature vectors produced by :class:`CSIFeatureExtractor`.

The fundamental insight from CMU DensePose WiFi (arXiv:2301.00250): the
human body causes measurable disturbance in WiFi CSI amplitude patterns.
Temporal variance of CSI amplitudes is the single strongest indicator.

Two model options are trained; deploy whichever scores better:

1. **SVM** — fast, interpretable, works with small training sets.
2. **Lightweight 1D CNN** — better accuracy with ≥ 500 samples,
   ONNX-exportable for Hailo deployment.

Requires labeled data from ``scripts/training/collect_csi_data.py``
(sessions ``empty`` + ``present_*``).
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
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from torch.utils.data import DataLoader, TensorDataset

logger = logging.getLogger("csi_presence_training")


# ======================================================================
# CNN architecture
# ======================================================================


class PresenceCNN(nn.Module):
    """Lightweight fully-connected classifier for CSI presence detection.

    ``input_dim → 64 → 32 → 16 → 1 (sigmoid)``

    Intentionally small for Hailo-8L deployment (~10 K parameters).
    """

    def __init__(self, input_dim: int) -> None:
        super().__init__()
        self.input_dim = input_dim
        self.net = nn.Sequential(
            nn.Linear(input_dim, 64),
            nn.ReLU(),
            nn.BatchNorm1d(64),
            nn.Dropout(0.3),
            nn.Linear(64, 32),
            nn.ReLU(),
            nn.BatchNorm1d(32),
            nn.Dropout(0.2),
            nn.Linear(32, 16),
            nn.ReLU(),
            nn.Linear(16, 1),
            nn.Sigmoid(),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x).squeeze(-1)


# ======================================================================
# Trainer
# ======================================================================


class PresenceModelTrainer:
    """Train, evaluate, and export CSI presence detection models."""

    def __init__(self, models_dir: str = "models/csi") -> None:
        self.models_dir = Path(models_dir)
        self.models_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # SVM
    # ------------------------------------------------------------------

    def train_svm(
        self,
        features: np.ndarray,
        labels: np.ndarray,
        *,
        version: str = "v0.1",
    ) -> dict:
        """Train an RBF-SVM presence classifier with 5-fold CV."""
        logger.info(
            "Training SVM: %d samples, %d features",
            features.shape[0],
            features.shape[1],
        )

        scaler = StandardScaler()
        scaled = scaler.fit_transform(np.nan_to_num(features, nan=0.0))

        model = SVC(
            kernel="rbf",
            C=10.0,
            gamma="scale",
            probability=True,
            class_weight="balanced",
        )

        cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
        cv_f1 = cross_val_score(model, scaled, labels, cv=cv, scoring="f1")
        logger.info("  CV F1: %s  mean=%.3f", cv_f1.round(3), cv_f1.mean())

        model.fit(scaled, labels)

        preds = model.predict(scaled)
        report = classification_report(
            labels, preds, output_dict=True, zero_division=0
        )
        cm = confusion_matrix(labels, preds)

        model_id = f"csi_presence_svm_{version}"
        joblib.dump(model, self.models_dir / f"{model_id}.joblib")
        joblib.dump(scaler, self.models_dir / f"{model_id}_scaler.joblib")

        # Extract F1 for the positive class (presence)
        pos_key = "1" if "1" in report else "1.0"
        train_f1 = float(report[pos_key]["f1-score"])

        result = {
            "model_id": model_id,
            "model_type": "svm_presence",
            "version": version,
            "samples": int(features.shape[0]),
            "features": int(features.shape[1]),
            "cv_f1_mean": round(float(cv_f1.mean()), 4),
            "cv_f1_std": round(float(cv_f1.std()), 4),
            "train_accuracy": round(float(report["accuracy"]), 4),
            "train_f1": round(train_f1, 4),
            "confusion_matrix": cm.tolist(),
        }

        _save_meta(self.models_dir, model_id, result)
        logger.info(
            "  Saved. accuracy=%.3f  CV F1=%.3f",
            result["train_accuracy"],
            result["cv_f1_mean"],
        )
        return result

    # ------------------------------------------------------------------
    # CNN
    # ------------------------------------------------------------------

    def train_cnn(
        self,
        features: np.ndarray,
        labels: np.ndarray,
        *,
        epochs: int = 50,
        batch_size: int = 64,
        learning_rate: float = 1e-3,
        version: str = "v0.1",
    ) -> dict:
        """Train a lightweight CNN presence classifier with ONNX export."""
        logger.info("Training CNN: %d samples", features.shape[0])

        scaler = StandardScaler()
        scaled = scaler.fit_transform(
            np.nan_to_num(features, nan=0.0)
        ).astype(np.float32)
        y = labels.astype(np.float32)

        # Train / val split
        n = len(scaled)
        idx = np.random.RandomState(42).permutation(n)
        n_val = max(int(n * 0.15), 1)
        trn_x, val_x = scaled[idx[n_val:]], scaled[idx[:n_val]]
        trn_y, val_y = y[idx[n_val:]], y[idx[:n_val]]

        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        model = PresenceCNN(input_dim=features.shape[1]).to(device)

        # Class weighting
        pos_count = max(int((labels == 1).sum()), 1)
        neg_count = max(int((labels == 0).sum()), 1)
        pos_w = torch.tensor([neg_count / pos_count], dtype=torch.float32).to(device)

        criterion = nn.BCELoss(weight=None)  # sigmoid already in model
        optimizer = optim.Adam(model.parameters(), lr=learning_rate)
        scheduler = optim.lr_scheduler.ReduceLROnPlateau(
            optimizer, patience=5, factor=0.5
        )

        loader = DataLoader(
            TensorDataset(torch.from_numpy(trn_x), torch.from_numpy(trn_y)),
            batch_size=batch_size,
            shuffle=True,
        )

        best_val_f1 = 0.0
        best_state: dict | None = None

        for epoch in range(epochs):
            model.train()
            for bx, by in loader:
                bx, by = bx.to(device), by.to(device)
                optimizer.zero_grad()
                loss = criterion(model(bx), by)
                loss.backward()
                optimizer.step()

            model.eval()
            with torch.no_grad():
                vp = model(torch.from_numpy(val_x).to(device)).cpu().numpy()
                vf1 = f1_score(val_y, (vp > 0.5).astype(int), zero_division=0)
                scheduler.step(1 - vf1)

            if vf1 > best_val_f1:
                best_val_f1 = vf1
                best_state = {
                    k: v.cpu().clone() for k, v in model.state_dict().items()
                }

            if (epoch + 1) % 10 == 0:
                logger.info(
                    "  Epoch %d/%d: val_f1=%.3f (best=%.3f)",
                    epoch + 1,
                    epochs,
                    vf1,
                    best_val_f1,
                )

        if best_state is not None:
            model.load_state_dict(best_state)

        # Save PyTorch checkpoint
        model_id = f"csi_presence_cnn_{version}"
        torch.save(
            {
                "model_state_dict": model.cpu().state_dict(),
                "input_dim": features.shape[1],
            },
            self.models_dir / f"{model_id}.pt",
        )
        joblib.dump(scaler, self.models_dir / f"{model_id}_scaler.joblib")

        # ONNX export
        model.eval()
        onnx_path = self.models_dir / f"{model_id}.onnx"
        torch.onnx.export(
            model,
            torch.randn(1, features.shape[1]),
            str(onnx_path),
            opset_version=13,
            input_names=["features"],
            output_names=["presence_prob"],
            dynamic_axes={
                "features": {0: "batch"},
                "presence_prob": {0: "batch"},
            },
        )

        result = {
            "model_id": model_id,
            "model_type": "cnn_presence",
            "version": version,
            "samples": int(features.shape[0]),
            "features": int(features.shape[1]),
            "epochs": epochs,
            "best_val_f1": round(best_val_f1, 4),
            "onnx_path": str(onnx_path),
        }

        _save_meta(self.models_dir, model_id, result)
        logger.info(
            "  Saved. best val F1=%.3f  ONNX: %s", best_val_f1, onnx_path
        )
        return result

    # ------------------------------------------------------------------
    # Loading / inference helpers
    # ------------------------------------------------------------------

    def load_svm(self, version: str = "v0.1"):
        mid = f"csi_presence_svm_{version}"
        model = joblib.load(self.models_dir / f"{mid}.joblib")
        scaler = joblib.load(self.models_dir / f"{mid}_scaler.joblib")
        return model, scaler

    def load_cnn(self, version: str = "v0.1") -> PresenceCNN:
        mid = f"csi_presence_cnn_{version}"
        ckpt = torch.load(
            self.models_dir / f"{mid}.pt", map_location="cpu", weights_only=False
        )
        model = PresenceCNN(input_dim=ckpt["input_dim"])
        model.load_state_dict(ckpt["model_state_dict"])
        model.eval()
        return model


# ======================================================================
# Helper
# ======================================================================


def _save_meta(models_dir: Path, model_id: str, data: dict) -> None:
    with open(models_dir / f"{model_id}_metadata.json", "w") as f:
        json.dump(data, f, indent=2, default=str)
