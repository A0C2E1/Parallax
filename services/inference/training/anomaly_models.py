"""Anomaly detection model training module.

Trains unsupervised models on historical observation feature vectors.
Models are trained on the ThinkStation and exported (``.joblib``) for edge
deployment on the Pi cluster.

Training strategy
~~~~~~~~~~~~~~~~~

1. **Global Isolation Forest** — trained on *all* observation types.
   Catches general cross-source anomalies.
2. **Per-source One-Class SVM** — trained per source type.  Catches
   source-specific anomalies (e.g. an unusual FIRMS detection relative
   to the FIRMS baseline).
3. (Future) **Autoencoder** — trained on sweep-level aggregate feature
   vectors.

All models assume the majority of the database is "normal" and that
anomalies are rare (``contamination`` / ``nu`` ≈ 0.05).
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import classification_report
from sklearn.preprocessing import StandardScaler
from sklearn.svm import OneClassSVM

logger = logging.getLogger("anomaly_training")


# ======================================================================
# Metadata
# ======================================================================


@dataclass
class ModelMetadata:
    """Tracks model provenance, hyper-parameters, and performance."""

    model_id: str
    model_type: str  # "isolation_forest", "one_class_svm", "autoencoder"
    version: str
    trained_at: str
    training_samples: int
    feature_count: int
    feature_names: list[str]
    hyperparameters: dict
    training_metrics: dict
    source_types_covered: list[str]
    notes: str = ""


# ======================================================================
# Trainer
# ======================================================================


class AnomalyModelTrainer:
    """Train, evaluate, and persist anomaly detection models."""

    def __init__(self, models_dir: str = "models/anomaly") -> None:
        self.models_dir = Path(models_dir)
        self.models_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Global Isolation Forest
    # ------------------------------------------------------------------

    def train_isolation_forest(
        self,
        features: np.ndarray,
        feature_names: list[str],
        *,
        contamination: float = 0.05,
        n_estimators: int = 200,
        max_samples: str | int = "auto",
        random_state: int = 42,
        version: str = "v0.1",
    ) -> tuple[IsolationForest, ModelMetadata]:
        """Train a global Isolation Forest on all observation types.

        Args:
            features: ``(N, D)`` array.  NaN is replaced with 0.
            feature_names: ordered list of feature labels.
            contamination: expected anomaly fraction (0.01 – 0.10).

        Returns:
            ``(trained_model, metadata)``
        """
        logger.info(
            "Training isolation forest: %d samples, %d features",
            features.shape[0],
            features.shape[1],
        )

        clean = np.nan_to_num(features, nan=0.0)

        scaler = StandardScaler()
        scaled = scaler.fit_transform(clean)

        model = IsolationForest(
            n_estimators=n_estimators,
            contamination=contamination,
            max_samples=max_samples,
            random_state=random_state,
            n_jobs=-1,
        )
        model.fit(scaled)

        scores = model.decision_function(scaled)
        predictions = model.predict(scaled)
        n_anom = int((predictions == -1).sum())

        logger.info(
            "Isolation forest trained — anomalies: %d/%d (%.1f%%)",
            n_anom,
            len(predictions),
            100 * n_anom / len(predictions),
        )

        # Persist
        model_id = f"isolation_forest_{version}"
        joblib.dump(model, self.models_dir / f"{model_id}.joblib")
        joblib.dump(scaler, self.models_dir / f"{model_id}_scaler.joblib")

        metadata = ModelMetadata(
            model_id=model_id,
            model_type="isolation_forest",
            version=version,
            trained_at=datetime.now(timezone.utc).isoformat(),
            training_samples=features.shape[0],
            feature_count=features.shape[1],
            feature_names=feature_names,
            hyperparameters={
                "n_estimators": n_estimators,
                "contamination": contamination,
                "max_samples": str(max_samples),
                "random_state": random_state,
            },
            training_metrics=_score_stats(scores, predictions),
            source_types_covered=["all"],
        )

        _save_metadata(self.models_dir, model_id, metadata)
        return model, metadata

    # ------------------------------------------------------------------
    # Per-source One-Class SVM
    # ------------------------------------------------------------------

    def train_per_source_svm(
        self,
        features_by_source: dict[str, np.ndarray],
        feature_names: list[str],
        *,
        nu: float = 0.05,
        kernel: str = "rbf",
        gamma: str = "scale",
        version: str = "v0.1",
        min_samples: int = 50,
    ) -> dict[str, tuple[OneClassSVM, ModelMetadata]]:
        """Train a One-Class SVM for each source type.

        Source types with fewer than *min_samples* observations are skipped.

        Returns:
            ``{source_type: (model, metadata)}``
        """
        results: dict[str, tuple[OneClassSVM, ModelMetadata]] = {}

        for source_type, features in features_by_source.items():
            if features.shape[0] < min_samples:
                logger.warning(
                    "Skipping %s: %d samples (need %d+)",
                    source_type,
                    features.shape[0],
                    min_samples,
                )
                continue

            logger.info(
                "Training OCSVM for %s: %d samples",
                source_type,
                features.shape[0],
            )

            clean = np.nan_to_num(features, nan=0.0)
            scaler = StandardScaler()
            scaled = scaler.fit_transform(clean)

            model = OneClassSVM(nu=nu, kernel=kernel, gamma=gamma)
            model.fit(scaled)

            scores = model.decision_function(scaled)
            predictions = model.predict(scaled)
            n_anom = int((predictions == -1).sum())

            model_id = f"ocsvm_{source_type}_{version}"
            joblib.dump(model, self.models_dir / f"{model_id}.joblib")
            joblib.dump(scaler, self.models_dir / f"{model_id}_scaler.joblib")

            metadata = ModelMetadata(
                model_id=model_id,
                model_type="one_class_svm",
                version=version,
                trained_at=datetime.now(timezone.utc).isoformat(),
                training_samples=features.shape[0],
                feature_count=features.shape[1],
                feature_names=feature_names,
                hyperparameters={
                    "nu": nu,
                    "kernel": kernel,
                    "gamma": gamma,
                },
                training_metrics=_score_stats(scores, predictions),
                source_types_covered=[source_type],
            )

            _save_metadata(self.models_dir, model_id, metadata)
            results[source_type] = (model, metadata)

            logger.info(
                "  %s: %d/%d anomalies",
                source_type,
                n_anom,
                features.shape[0],
            )

        return results

    # ------------------------------------------------------------------
    # Evaluation
    # ------------------------------------------------------------------

    def evaluate_model(
        self,
        model: IsolationForest | OneClassSVM,
        scaler: StandardScaler,
        test_features: np.ndarray,
        test_labels: np.ndarray | None = None,
    ) -> dict:
        """Evaluate a trained model on held-out test data.

        Args:
            test_labels: Optional ground truth (1 = normal, -1 = anomaly).
        """
        clean = np.nan_to_num(test_features, nan=0.0)
        scaled = scaler.transform(clean)
        scores = model.decision_function(scaled)
        predictions = model.predict(scaled)

        result: dict = {
            "test_samples": len(test_features),
            "predicted_anomalies": int((predictions == -1).sum()),
            "predicted_normal": int((predictions == 1).sum()),
            "anomaly_rate": round(float((predictions == -1).mean()), 4),
            "score_distribution": {
                "mean": round(float(scores.mean()), 4),
                "std": round(float(scores.std()), 4),
                "p5": round(float(np.percentile(scores, 5)), 4),
                "p95": round(float(np.percentile(scores, 95)), 4),
            },
        }

        if test_labels is not None:
            report = classification_report(
                test_labels, predictions, output_dict=True, zero_division=0
            )
            result["classification_report"] = report

        return result

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def load_model(
        self, model_id: str
    ) -> tuple[IsolationForest | OneClassSVM, StandardScaler, ModelMetadata]:
        """Load a trained model, its scaler, and metadata from disk."""
        model = joblib.load(self.models_dir / f"{model_id}.joblib")
        scaler = joblib.load(self.models_dir / f"{model_id}_scaler.joblib")

        meta_path = self.models_dir / f"{model_id}_metadata.json"
        with open(meta_path) as f:
            metadata = ModelMetadata(**json.load(f))

        return model, scaler, metadata

    def list_models(self) -> list[ModelMetadata]:
        """List all models in the models directory."""
        results: list[ModelMetadata] = []
        for meta_path in sorted(self.models_dir.glob("*_metadata.json")):
            try:
                with open(meta_path) as f:
                    results.append(ModelMetadata(**json.load(f)))
            except Exception as exc:
                logger.warning("Failed to load %s: %s", meta_path, exc)
        return results


# ======================================================================
# Helpers
# ======================================================================


def _score_stats(scores: np.ndarray, predictions: np.ndarray) -> dict:
    """Compute standard score statistics for metadata."""
    n_anom = int((predictions == -1).sum())
    total = len(predictions)
    return {
        "anomaly_count": n_anom,
        "anomaly_rate": round(n_anom / total, 4) if total else 0.0,
        "score_mean": round(float(scores.mean()), 4),
        "score_std": round(float(scores.std()), 4),
        "score_min": round(float(scores.min()), 4),
        "score_max": round(float(scores.max()), 4),
        "score_p5": round(float(np.percentile(scores, 5)), 4),
        "score_p95": round(float(np.percentile(scores, 95)), 4),
    }


def _save_metadata(
    models_dir: Path, model_id: str, metadata: ModelMetadata
) -> None:
    """Write metadata JSON alongside the model file."""
    meta_path = models_dir / f"{model_id}_metadata.json"
    with open(meta_path, "w") as f:
        json.dump(asdict(metadata), f, indent=2)
    logger.info("Model saved: %s", models_dir / f"{model_id}.joblib")
