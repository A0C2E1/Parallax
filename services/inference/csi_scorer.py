"""CSI Intelligence Scorer — runs Tier 1–3 models on live CSI data.

Deployed on nexus-ai alongside the general anomaly scorer. Consumes CSI
observations, maintains per-node frame buffers, extracts features, and
scores across all three tiers:

* **Tier 1**: Presence detection (SVM or CNN)
* **Tier 2**: Motion anomaly (reconstruction error)
* **Tier 3**: Environment fingerprint (one-class SVM per node)

Observations that exceed thresholds are converted to ``CandidateEvent``
records for the rules engine and dashboard.
"""

from __future__ import annotations

import logging
from pathlib import Path

import joblib
import numpy as np

from services.normalization.csi_features import CSIFeatureExtractor, CSIFrame
from services.shared.schemas import AlertTier, CandidateEventCreate, ObservationRead

logger = logging.getLogger("csi_scorer")


class CSIScorer:
    """Score CSI observations across all three intelligence tiers."""

    def __init__(
        self,
        models_dir: str = "models/csi",
        version: str = "v0.1",
        buffer_size: int = 50,
    ) -> None:
        self.models_dir = Path(models_dir)
        self.version = version
        self.extractor = CSIFeatureExtractor()

        # Tier 1 — presence
        self._presence_model = None
        self._presence_scaler = None
        self._presence_type: str | None = None  # "svm" or "cnn"

        # Tier 2 — motion anomaly
        self._motion_model = None
        self._motion_scaler = None
        self._motion_thresholds: dict[str, float] = {}

        # Tier 3 — fingerprint (per node)
        self._fp_models: dict[str, tuple] = {}  # node_id → (model, scaler)

        # Per-node frame buffers
        self._buffers: dict[str, list[CSIFrame]] = {}
        self._buffer_size = buffer_size

        self._loaded = False

    # ------------------------------------------------------------------
    # Model loading
    # ------------------------------------------------------------------

    def load_models(self) -> None:
        """Load all available CSI models from ``models_dir``."""
        logger.info("Loading CSI models from %s …", self.models_dir)

        # ---- Tier 1: Presence ----
        svm_path = self.models_dir / f"csi_presence_svm_{self.version}.joblib"
        if svm_path.exists():
            self._presence_model = joblib.load(svm_path)
            self._presence_scaler = joblib.load(
                self.models_dir / f"csi_presence_svm_{self.version}_scaler.joblib"
            )
            self._presence_type = "svm"
            logger.info("  Tier 1: presence SVM loaded")

        cnn_path = self.models_dir / f"csi_presence_cnn_{self.version}.pt"
        if cnn_path.exists():
            import torch
            from services.inference.training.csi_presence import PresenceCNN

            ckpt = torch.load(cnn_path, map_location="cpu", weights_only=False)
            m = PresenceCNN(input_dim=ckpt["input_dim"])
            m.load_state_dict(ckpt["model_state_dict"])
            m.eval()
            self._presence_model = m
            self._presence_scaler = joblib.load(
                self.models_dir / f"csi_presence_cnn_{self.version}_scaler.joblib"
            )
            self._presence_type = "cnn"
            logger.info("  Tier 1: presence CNN loaded (preferred)")

        # ---- Tier 2: Motion anomaly ----
        motion_path = self.models_dir / f"csi_motion_ae_{self.version}.pt"
        if motion_path.exists():
            import torch
            from services.inference.training.csi_motion import MotionAnomalyAutoencoder

            ckpt = torch.load(motion_path, map_location="cpu", weights_only=False)
            m = MotionAnomalyAutoencoder(
                input_dim=ckpt["input_dim"], latent_dim=ckpt["latent_dim"]
            )
            m.load_state_dict(ckpt["model_state_dict"])
            m.eval()
            self._motion_model = m
            self._motion_scaler = joblib.load(
                self.models_dir / f"csi_motion_ae_{self.version}_scaler.joblib"
            )
            self._motion_thresholds = {
                "p90": ckpt["threshold_p90"],
                "p95": ckpt["threshold_p95"],
                "p99": ckpt["threshold_p99"],
            }
            logger.info("  Tier 2: motion AE loaded")

        # ---- Tier 3: Fingerprint (per node) ----
        for fp in self.models_dir.glob(f"csi_fingerprint_*_{self.version}.joblib"):
            nid = (
                fp.stem.replace("csi_fingerprint_", "")
                .replace(f"_{self.version}", "")
            )
            scaler_path = self.models_dir / f"csi_fingerprint_{nid}_{self.version}_scaler.joblib"
            if scaler_path.exists():
                self._fp_models[nid] = (
                    joblib.load(fp),
                    joblib.load(scaler_path),
                )
                logger.info("  Tier 3: fingerprint for %s", nid)

        # Baselines
        bl_path = self.models_dir / "csi_baselines.npz"
        if bl_path.exists():
            self.extractor.load_baselines(str(bl_path))
            logger.info("  Baselines loaded")

        self._loaded = True

    # ------------------------------------------------------------------
    # Scoring
    # ------------------------------------------------------------------

    def score_observation(self, obs: ObservationRead) -> dict:
        """Score one CSI observation across all loaded tiers."""
        if not self._loaded:
            self.load_models()

        ss = obs.signal_summary if isinstance(obs.signal_summary, dict) else {}
        frame = self.extractor.parse_observation_to_frame(ss)
        if frame is None:
            return {"error": "Could not parse CSI frame"}

        node = frame.node_id

        # Buffer management
        buf = self._buffers.setdefault(node, [])
        buf.append(frame)
        if len(buf) > self._buffer_size:
            self._buffers[node] = buf[-self._buffer_size :]
            buf = self._buffers[node]

        # Feature extraction
        features = self.extractor.extract_all(buf, node)
        feat_2d = np.nan_to_num(features, nan=0.0).reshape(1, -1).astype(np.float32)

        result: dict = {"node_id": node, "window_size": len(buf)}

        # Tier 1
        result["presence"] = self._tier1(feat_2d)

        # Tier 2 (needs >= 10 frames)
        if self._motion_model is not None and len(buf) >= 10:
            t_feat = self.extractor.extract_temporal_features(buf)
            c_feat = self.extractor.extract_correlation_features(buf)
            combined = np.concatenate([t_feat, c_feat]).reshape(1, -1).astype(np.float32)
            result["motion_anomaly"] = self._tier2(combined)

        # Tier 3
        if node in self._fp_models and len(buf) >= 10:
            fp_feat = self.extractor.extract_fingerprint_features(buf, node)
            result["fingerprint"] = self._tier3(fp_feat.reshape(1, -1).astype(np.float32), node)

        return result

    # ------------------------------------------------------------------
    # Per-tier scorers
    # ------------------------------------------------------------------

    def _tier1(self, features: np.ndarray) -> dict:
        if self._presence_model is None:
            return {"available": False}

        scaled = self._presence_scaler.transform(features)

        if self._presence_type == "svm":
            prob = float(self._presence_model.predict_proba(scaled)[0][1])
        else:
            import torch
            with torch.no_grad():
                prob = float(self._presence_model(torch.from_numpy(scaled.astype(np.float32))).item())

        return {
            "available": True,
            "present": prob > 0.5,
            "probability": round(prob, 4),
            "model_type": self._presence_type,
        }

    def _tier2(self, features: np.ndarray) -> dict:
        import torch

        scaled = self._motion_scaler.transform(features)
        with torch.no_grad():
            err = float(
                self._motion_model.reconstruction_error(
                    torch.from_numpy(scaled.astype(np.float32))
                ).item()
            )

        return {
            "available": True,
            "reconstruction_error": round(err, 6),
            "is_anomalous": err > self._motion_thresholds.get("p95", 1e9),
            "is_extreme": err > self._motion_thresholds.get("p99", 1e9),
            "thresholds": self._motion_thresholds,
        }

    def _tier3(self, features: np.ndarray, node_id: str) -> dict:
        model, scaler = self._fp_models[node_id]
        scaled = scaler.transform(features)
        score = float(model.decision_function(scaled)[0])
        pred = int(model.predict(scaled)[0])

        return {
            "available": True,
            "environment_changed": pred == -1,
            "score": round(score, 4),
            "node_id": node_id,
        }

    # ------------------------------------------------------------------
    # Score → Candidate Event conversion
    # ------------------------------------------------------------------

    def score_to_events(
        self, obs: ObservationRead, scores: dict
    ) -> list[CandidateEventCreate]:
        """Convert tier scores to Candidate Events when thresholds are exceeded."""
        events: list[CandidateEventCreate] = []
        node = scores.get("node_id", "unknown")

        # Tier 1: presence
        pr = scores.get("presence", {})
        if pr.get("present") and pr.get("probability", 0) > 0.8:
            events.append(
                CandidateEventCreate(
                    event_type_candidate="csi_presence_detected",
                    alert_tier=AlertTier.ROUTINE,
                    time_window_start=obs.timestamp_start,
                    time_window_end=obs.timestamp_end or obs.timestamp_start,
                    lat=obs.lat,
                    lon=obs.lon,
                    source_count=1,
                    domain_count=1,
                    confidence_score=pr["probability"],
                    model_version=f"csi_presence_{self.version}",
                    explanation_summary=(
                        f"Presence detected by {node} "
                        f"(prob={pr['probability']:.2f})"
                    ),
                    explanation_detail={"tier": 1, "scores": scores},
                )
            )

        # Tier 2: motion anomaly
        ma = scores.get("motion_anomaly", {})
        if ma.get("is_anomalous"):
            tier = AlertTier.FLASH if ma.get("is_extreme") else AlertTier.PRIORITY
            conf = min(
                ma["reconstruction_error"]
                / max(self._motion_thresholds.get("p99", 1), 1e-8),
                0.95,
            )
            events.append(
                CandidateEventCreate(
                    event_type_candidate="csi_motion_anomaly",
                    alert_tier=tier,
                    time_window_start=obs.timestamp_start,
                    time_window_end=obs.timestamp_end or obs.timestamp_start,
                    lat=obs.lat,
                    lon=obs.lon,
                    source_count=1,
                    domain_count=1,
                    confidence_score=round(conf, 4),
                    model_version=f"csi_motion_{self.version}",
                    explanation_summary=(
                        f"Motion anomaly at {node} "
                        f"(error={ma['reconstruction_error']:.4f})"
                    ),
                    explanation_detail={"tier": 2, "scores": scores},
                )
            )

        # Tier 3: fingerprint change
        fp = scores.get("fingerprint", {})
        if fp.get("environment_changed"):
            events.append(
                CandidateEventCreate(
                    event_type_candidate="csi_environment_change",
                    alert_tier=AlertTier.PRIORITY,
                    time_window_start=obs.timestamp_start,
                    time_window_end=obs.timestamp_end or obs.timestamp_start,
                    lat=obs.lat,
                    lon=obs.lon,
                    source_count=1,
                    domain_count=1,
                    confidence_score=0.75,
                    model_version=f"csi_fingerprint_{self.version}",
                    explanation_summary=(
                        f"Environment change at {node} "
                        f"(score={fp['score']:.4f})"
                    ),
                    explanation_detail={"tier": 3, "scores": scores},
                )
            )

        return events
