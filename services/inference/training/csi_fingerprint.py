"""Tier 3: WiFi CSI Environment Fingerprinting.

Learns the steady-state CSI signature of each sensing space and detects
when the environment changes. Changes include: new furniture, structural
modifications, door/window state changes, or unauthorised modifications
to the monitored space.

Each ESP32-S3 node has its own fingerprint model (the CSI signature is
node-specific — it encodes the multipath profile between *that* node's
antenna and the surrounding walls/objects).

Approach:

* **One-Class SVM** per node, trained on fingerprint features from
  ``empty`` baseline sessions.
* Deviation from the learned signature triggers an alert.
* A reference baseline vector (mean amplitude per subcarrier) is stored
  alongside the model for human-readable comparison.

This is the slowest-changing intelligence tier: environments don't
change often, so detections are infrequent but significant.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import joblib
import numpy as np
from sklearn.preprocessing import StandardScaler
from sklearn.svm import OneClassSVM

logger = logging.getLogger("csi_fingerprint_training")


class EnvironmentFingerprintTrainer:
    """Train, persist, and load per-node environment fingerprint models."""

    def __init__(self, models_dir: str = "models/csi") -> None:
        self.models_dir = Path(models_dir)
        self.models_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Training
    # ------------------------------------------------------------------

    def train_per_node(
        self,
        features_by_node: dict[str, np.ndarray],
        *,
        nu: float = 0.05,
        kernel: str = "rbf",
        gamma: str = "scale",
        min_samples: int = 30,
        version: str = "v0.1",
    ) -> dict[str, dict]:
        """Train one fingerprint model per node.

        Args:
            features_by_node: ``{node_id: (N, D)}`` from **empty** baseline
                sessions.
            nu: Upper bound on the fraction of training errors (outlier
                budget).

        Returns:
            ``{node_id: metadata_dict}``
        """
        results: dict[str, dict] = {}

        for node_id, features in features_by_node.items():
            if features.shape[0] < min_samples:
                logger.warning(
                    "Skipping %s: %d samples (need %d+)",
                    node_id,
                    features.shape[0],
                    min_samples,
                )
                continue

            logger.info(
                "Training fingerprint for %s: %s", node_id, features.shape
            )

            scaler = StandardScaler()
            scaled = scaler.fit_transform(
                np.nan_to_num(features, nan=0.0)
            )

            model = OneClassSVM(nu=nu, kernel=kernel, gamma=gamma)
            model.fit(scaled)

            scores = model.decision_function(scaled)
            preds = model.predict(scaled)
            n_out = int((preds == -1).sum())

            # Persist
            model_id = f"csi_fingerprint_{node_id}_{version}"
            joblib.dump(model, self.models_dir / f"{model_id}.joblib")
            joblib.dump(scaler, self.models_dir / f"{model_id}_scaler.joblib")

            # Save mean baseline vector for human-readable comparison
            baseline = np.mean(features, axis=0)
            np.save(self.models_dir / f"{model_id}_baseline.npy", baseline)

            meta = {
                "model_id": model_id,
                "model_type": "environment_fingerprint",
                "node_id": node_id,
                "version": version,
                "samples": int(features.shape[0]),
                "feature_dim": int(features.shape[1]),
                "nu": nu,
                "outlier_count": n_out,
                "outlier_rate": round(n_out / len(preds), 4),
                "score_mean": round(float(scores.mean()), 4),
                "score_std": round(float(scores.std()), 4),
                "score_min": round(float(scores.min()), 4),
            }

            with open(
                self.models_dir / f"{model_id}_metadata.json", "w"
            ) as f:
                json.dump(meta, f, indent=2)

            results[node_id] = meta
            logger.info(
                "  %s: outlier_rate=%.2f%%", node_id, meta["outlier_rate"] * 100
            )

        return results

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def load_model(
        self, node_id: str, version: str = "v0.1"
    ) -> tuple[OneClassSVM, StandardScaler, np.ndarray]:
        """Load model, scaler, and baseline reference for a node.

        Returns:
            ``(model, scaler, baseline_vector)``
        """
        model_id = f"csi_fingerprint_{node_id}_{version}"
        model = joblib.load(self.models_dir / f"{model_id}.joblib")
        scaler = joblib.load(self.models_dir / f"{model_id}_scaler.joblib")
        baseline = np.load(self.models_dir / f"{model_id}_baseline.npy")
        return model, scaler, baseline

    def list_node_models(self, version: str = "v0.1") -> list[str]:
        """Return node IDs that have trained fingerprint models."""
        prefix = f"csi_fingerprint_"
        suffix = f"_{version}.joblib"
        nodes: list[str] = []
        for p in self.models_dir.glob(f"{prefix}*{suffix}"):
            name = p.stem  # csi_fingerprint_<node_id>_<version>
            node_id = name.replace(prefix, "").replace(f"_{version}", "")
            nodes.append(node_id)
        return sorted(nodes)

    # ------------------------------------------------------------------
    # Scoring
    # ------------------------------------------------------------------

    def score(
        self,
        node_id: str,
        features: np.ndarray,
        version: str = "v0.1",
    ) -> dict:
        """Score fingerprint features for a node.

        Returns:
            ``{"is_changed": bool, "score": float, "deviation_from_baseline": float}``
        """
        model, scaler, baseline = self.load_model(node_id, version)
        scaled = scaler.transform(
            np.nan_to_num(features.reshape(1, -1), nan=0.0)
        )

        raw_score = float(model.decision_function(scaled)[0])
        pred = int(model.predict(scaled)[0])

        # Baseline deviation (L2 norm of difference)
        bl_dev = float(
            np.linalg.norm(features - baseline[: len(features)])
        )

        return {
            "is_changed": pred == -1,
            "score": round(raw_score, 4),
            "deviation_from_baseline": round(bl_dev, 4),
            "node_id": node_id,
        }
