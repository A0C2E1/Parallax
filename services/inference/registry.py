"""Model registry — tracks trained model versions, metrics, and deployment status.

Persists a ``registry.json`` in the models directory.  Each entry records
training provenance, evaluation results, and lifecycle status
(trained → deployed → retired).

Usage::

    registry = ModelRegistry("models/anomaly")
    registry.register("isolation_forest_v0.1", metadata)
    registry.set_status("isolation_forest_v0.1", "deployed")
    registry.add_evaluation("isolation_forest_v0.1", "test_set_2024q2", metrics)
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger("model_registry")


class ModelRegistry:
    """JSON-backed model registry."""

    def __init__(self, models_dir: str = "models/anomaly") -> None:
        self.models_dir = Path(models_dir)
        self.registry_path = self.models_dir / "registry.json"
        self._entries: list[dict] = []
        self._load()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _load(self) -> None:
        if self.registry_path.exists():
            try:
                with open(self.registry_path) as f:
                    self._entries = json.load(f)
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning("Failed to load registry: %s", exc)
                self._entries = []
        else:
            self._entries = []

    def _save(self) -> None:
        self.models_dir.mkdir(parents=True, exist_ok=True)
        with open(self.registry_path, "w") as f:
            json.dump(self._entries, f, indent=2, default=str)

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register(self, model_id: str, metadata: dict) -> None:
        """Register (or update) a model entry."""
        entry = {
            "model_id": model_id,
            "registered_at": datetime.now(timezone.utc).isoformat(),
            "status": "trained",
            "metadata": metadata,
        }

        for i, e in enumerate(self._entries):
            if e["model_id"] == model_id:
                self._entries[i] = entry
                self._save()
                logger.info("Updated registry: %s", model_id)
                return

        self._entries.append(entry)
        self._save()
        logger.info("Registered model: %s", model_id)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def set_status(self, model_id: str, status: str) -> bool:
        """Set status to ``trained``, ``deployed``, or ``retired``.

        Returns True if the model was found and updated.
        """
        for entry in self._entries:
            if entry["model_id"] == model_id:
                entry["status"] = status
                entry["status_updated_at"] = datetime.now(timezone.utc).isoformat()
                self._save()
                logger.info("Model %s → %s", model_id, status)
                return True
        return False

    # ------------------------------------------------------------------
    # Evaluations
    # ------------------------------------------------------------------

    def add_evaluation(
        self, model_id: str, eval_name: str, metrics: dict
    ) -> bool:
        """Append evaluation results to a model entry."""
        for entry in self._entries:
            if entry["model_id"] == model_id:
                entry.setdefault("evaluations", []).append(
                    {
                        "name": eval_name,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "metrics": metrics,
                    }
                )
                self._save()
                return True
        return False

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def get_all(self) -> list[dict]:
        return list(self._entries)

    def get_model(self, model_id: str) -> dict | None:
        for e in self._entries:
            if e["model_id"] == model_id:
                return e
        return None

    def get_active_models(self) -> list[dict]:
        """Return models with ``status == 'deployed'``."""
        return [e for e in self._entries if e.get("status") == "deployed"]

    def get_by_type(self, model_type: str) -> list[dict]:
        """Filter by ``metadata.model_type``."""
        return [
            e
            for e in self._entries
            if e.get("metadata", {}).get("model_type") == model_type
        ]
