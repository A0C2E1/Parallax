"""Real-time anomaly scorer — runs on nexus-ai (Hailo-8).

Loads trained models in priority order (HEF > ONNX > joblib), extracts
features from incoming observations, and produces normalised anomaly
scores via a weighted ensemble.

Scoring modes:

* **Per-observation**: Isolation Forest + per-source OCSVM
* **Per-sweep**: autoencoder reconstruction error
* **Combined**: weighted average across all available models

Usage::

    scorer = AnomalyScorer(models_dir="models/anomaly", version="v0.1")
    scorer.load_models()

    result = scorer.score_observation(obs)
    # result["combined_score"]  0.0 (normal) … 1.0 (anomalous)
    # result["is_anomaly"]      True if combined_score > 0.5
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from services.normalization.feature_extraction import FeatureExtractor
from services.shared.schemas import AlertTier, CandidateEventCreate, ObservationRead

logger = logging.getLogger("anomaly_scorer")

# Ensemble weights
_MODEL_WEIGHTS = {
    "isolation_forest": 0.40,
    "ocsvm": 0.35,
    "autoencoder": 0.25,
}


class AnomalyScorer:
    """Score observations for anomalousness using an ensemble of models."""

    def __init__(
        self,
        models_dir: str = "models/anomaly",
        version: str = "v0.1",
    ) -> None:
        self.models_dir = Path(models_dir)
        self.version = version
        self.extractor = FeatureExtractor()

        # Model slots
        self._if_model = None
        self._if_scaler = None
        self._ocsvm: dict[str, tuple] = {}  # source_type → (model, scaler)
        self._autoencoder = None
        self._ae_p95: float = 0.0
        self._ae_p99: float = 0.0
        self._onnx_sessions: dict[str, Any] = {}
        self._loaded = False

    # ------------------------------------------------------------------
    # Model loading
    # ------------------------------------------------------------------

    def load_models(self) -> None:
        """Load all available models from ``models_dir``."""
        logger.info("Loading models from %s …", self.models_dir)

        # Normalisation parameters
        norm_path = self.models_dir / "normalization_params.npz"
        if norm_path.exists():
            self.extractor.load_normalization(str(norm_path))
            logger.info("  Normalisation params loaded")
        else:
            logger.warning("  No normalisation params — raw features will be used")

        # Global isolation forest
        if_id = f"isolation_forest_{self.version}"
        self._if_model, self._if_scaler = self._load_sklearn(if_id)

        # Per-source OCSVMs
        for p in self.models_dir.glob(f"ocsvm_*_{self.version}.joblib"):
            mid = p.stem
            src = mid.replace("ocsvm_", "").replace(f"_{self.version}", "")
            m, s = self._load_sklearn(mid)
            if m is not None:
                self._ocsvm[src] = (m, s)

        # Autoencoder
        ae_path = self.models_dir / f"autoencoder_{self.version}.pt"
        if ae_path.exists():
            self._load_autoencoder(ae_path)

        # ONNX sessions (alternative runtime)
        for onnx_path in self.models_dir.glob("*.onnx"):
            self._load_onnx(onnx_path)

        self._loaded = True
        logger.info(
            "Models ready — IF=%s, OCSVM=%d sources, AE=%s, ONNX=%d",
            "yes" if self._if_model else "no",
            len(self._ocsvm),
            "yes" if self._autoencoder else "no",
            len(self._onnx_sessions),
        )

    # ------------------------------------------------------------------
    # Single-observation scoring
    # ------------------------------------------------------------------

    def score_observation(self, obs: ObservationRead) -> dict:
        """Score one observation.  Returns a dict with ``combined_score``,
        ``is_anomaly``, and per-model breakdowns."""
        self._ensure_loaded()

        feat = self.extractor.extract_single(obs)
        feat_clean = np.nan_to_num(feat, nan=0.0).reshape(1, -1).astype(np.float32)

        model_scores: dict[str, dict] = {}

        # ---- Isolation Forest ----
        if self._if_model is not None and self._if_scaler is not None:
            scaled = self._if_scaler.transform(feat_clean)
            raw = float(self._if_model.decision_function(scaled)[0])
            pred = int(self._if_model.predict(scaled)[0])
            model_scores["isolation_forest"] = {
                "raw_score": round(raw, 4),
                "is_anomaly": pred == -1,
                "normalized_score": round(_if_normalize(raw), 4),
            }

        # ---- Per-source OCSVM ----
        src = obs.source_type if isinstance(obs.source_type, str) else obs.source_type.value
        if src in self._ocsvm:
            model, scaler = self._ocsvm[src]
            scaled = scaler.transform(feat_clean)
            raw = float(model.decision_function(scaled)[0])
            pred = int(model.predict(scaled)[0])
            model_scores["ocsvm"] = {
                "raw_score": round(raw, 4),
                "is_anomaly": pred == -1,
                "normalized_score": round(_svm_normalize(raw), 4),
                "source_type": src,
            }

        # ---- Autoencoder ----
        if self._autoencoder is not None:
            import torch

            with torch.no_grad():
                err = float(
                    self._autoencoder.reconstruction_error(
                        torch.from_numpy(feat_clean)
                    ).item()
                )
            model_scores["autoencoder"] = {
                "reconstruction_error": round(err, 6),
                "is_anomaly": err > self._ae_p95,
                "is_extreme_anomaly": err > self._ae_p99,
                "normalized_score": round(
                    min(err / max(self._ae_p99 * 2, 1e-8), 1.0), 4
                ),
            }

        combined = _combine(model_scores)

        return {
            "is_anomaly": combined > 0.5,
            "combined_score": round(combined, 4),
            "model_scores": model_scores,
            "model_version": self.version,
        }

    # ------------------------------------------------------------------
    # Batch scoring
    # ------------------------------------------------------------------

    def score_batch(self, observations: list[ObservationRead]) -> list[dict]:
        """Score *N* observations. Batches the Isolation Forest pass."""
        self._ensure_loaded()
        if not observations:
            return []

        feats = self.extractor.extract_batch(observations)
        feats_clean = np.nan_to_num(feats, nan=0.0).astype(np.float32)

        # Batch IF
        if_raw: np.ndarray | None = None
        if_pred: np.ndarray | None = None
        if self._if_model is not None and self._if_scaler is not None:
            scaled = self._if_scaler.transform(feats_clean)
            if_raw = self._if_model.decision_function(scaled)
            if_pred = self._if_model.predict(scaled)

        results: list[dict] = []
        for i, obs in enumerate(observations):
            model_scores: dict[str, dict] = {}

            if if_raw is not None:
                model_scores["isolation_forest"] = {
                    "raw_score": round(float(if_raw[i]), 4),
                    "is_anomaly": int(if_pred[i]) == -1,
                    "normalized_score": round(_if_normalize(float(if_raw[i])), 4),
                }

            src = (
                obs.source_type
                if isinstance(obs.source_type, str)
                else obs.source_type.value
            )
            if src in self._ocsvm:
                m, s = self._ocsvm[src]
                sc = s.transform(feats_clean[i : i + 1])
                raw = float(m.decision_function(sc)[0])
                pred = int(m.predict(sc)[0])
                model_scores["ocsvm"] = {
                    "raw_score": round(raw, 4),
                    "is_anomaly": pred == -1,
                    "normalized_score": round(_svm_normalize(raw), 4),
                }

            combined = _combine(model_scores)
            results.append(
                {
                    "is_anomaly": combined > 0.5,
                    "combined_score": round(combined, 4),
                    "model_scores": model_scores,
                    "model_version": self.version,
                }
            )

        return results

    # ------------------------------------------------------------------
    # Score → CandidateEvent conversion
    # ------------------------------------------------------------------

    def scores_to_candidate_events(
        self,
        observations: list[ObservationRead],
        scores: list[dict],
        threshold: float = 0.6,
    ) -> list[CandidateEventCreate]:
        """Convert high-scoring anomalies to Candidate Events."""
        events: list[CandidateEventCreate] = []

        for obs, info in zip(observations, scores):
            combined = info["combined_score"]
            if combined < threshold:
                continue

            tier = (
                AlertTier.FLASH
                if combined > 0.85
                else AlertTier.PRIORITY
                if combined > 0.7
                else AlertTier.ROUTINE
            )

            flagged = [
                f"{k}: {v.get('normalized_score', '?')}"
                for k, v in info.get("model_scores", {}).items()
                if v.get("is_anomaly")
            ]

            src = (
                obs.source_type
                if isinstance(obs.source_type, str)
                else obs.source_type.value
            )

            events.append(
                CandidateEventCreate(
                    event_type_candidate=f"ml_anomaly_{src}",
                    alert_tier=tier,
                    time_window_start=obs.timestamp_start,
                    time_window_end=obs.timestamp_end or obs.timestamp_start,
                    lat=obs.lat,
                    lon=obs.lon,
                    source_count=1,
                    domain_count=1,
                    supporting_observations=(
                        [obs.observation_id]
                        if hasattr(obs, "observation_id")
                        else None
                    ),
                    confidence_score=combined,
                    model_version=f"anomaly_{self.version}",
                    explanation_summary=(
                        f"ML anomaly: {src} scored {combined:.2f} "
                        f"({len(flagged)} model(s) flagged)"
                    ),
                    explanation_detail={
                        "scorer": "anomaly_ensemble",
                        "combined_score": combined,
                        "model_scores": info["model_scores"],
                        "threshold": threshold,
                    },
                )
            )

        return events

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _ensure_loaded(self) -> None:
        if not self._loaded:
            self.load_models()

    def _load_sklearn(self, model_id: str):
        model_path = self.models_dir / f"{model_id}.joblib"
        scaler_path = self.models_dir / f"{model_id}_scaler.joblib"
        if model_path.exists() and scaler_path.exists():
            logger.info("  Loaded sklearn: %s", model_id)
            return joblib.load(model_path), joblib.load(scaler_path)
        return None, None

    def _load_autoencoder(self, path: Path) -> None:
        import torch
        from services.inference.training.autoencoder import AnomalyAutoencoder

        ckpt = torch.load(path, map_location="cpu", weights_only=False)
        model = AnomalyAutoencoder(
            input_dim=ckpt["input_dim"], latent_dim=ckpt["latent_dim"]
        )
        model.load_state_dict(ckpt["model_state_dict"])
        model.eval()
        self._autoencoder = model
        self._ae_p95 = ckpt.get("threshold_p95", 0.1)
        self._ae_p99 = ckpt.get("threshold_p99", 0.5)
        logger.info(
            "  Loaded autoencoder: %d→%d (p95=%.4f)",
            ckpt["input_dim"],
            ckpt["latent_dim"],
            self._ae_p95,
        )

    def _load_onnx(self, path: Path) -> None:
        try:
            import onnxruntime as ort

            self._onnx_sessions[path.stem] = ort.InferenceSession(str(path))
            logger.info("  Loaded ONNX: %s", path.stem)
        except Exception as exc:
            logger.debug("  ONNX load failed (%s): %s", path.stem, exc)


# ======================================================================
# Score normalisation helpers
# ======================================================================


def _if_normalize(raw: float) -> float:
    """Isolation Forest: negative = anomaly, positive = normal → 0..1"""
    return max(0.0, min(1.0, 0.5 - raw))


def _svm_normalize(raw: float) -> float:
    """One-Class SVM: negative = anomaly → 0..1"""
    return max(0.0, min(1.0, 0.5 - raw * 0.1))


def _combine(model_scores: dict[str, dict]) -> float:
    """Weighted ensemble of available model normalised scores."""
    total_w = 0.0
    total_s = 0.0
    for name, info in model_scores.items():
        w = _MODEL_WEIGHTS.get(name, 0.2)
        total_s += w * info.get("normalized_score", 0.0)
        total_w += w
    return total_s / total_w if total_w > 0 else 0.0
