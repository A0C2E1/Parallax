"""Tests for the model registry."""

from __future__ import annotations

import pytest

from services.inference.registry import ModelRegistry


@pytest.fixture
def registry(tmp_path) -> ModelRegistry:
    return ModelRegistry(models_dir=str(tmp_path))


class TestRegister:
    def test_register(self, registry: ModelRegistry):
        registry.register("model_a", {"model_type": "isolation_forest"})
        assert len(registry.get_all()) == 1
        assert registry.get_all()[0]["model_id"] == "model_a"
        assert registry.get_all()[0]["status"] == "trained"

    def test_register_update(self, registry: ModelRegistry):
        registry.register("model_a", {"v": 1})
        registry.register("model_a", {"v": 2})
        assert len(registry.get_all()) == 1
        assert registry.get_model("model_a")["metadata"]["v"] == 2


class TestStatus:
    def test_set_deployed(self, registry: ModelRegistry):
        registry.register("m1", {})
        assert registry.set_status("m1", "deployed") is True
        assert registry.get_model("m1")["status"] == "deployed"

    def test_set_retired(self, registry: ModelRegistry):
        registry.register("m1", {})
        registry.set_status("m1", "deployed")
        registry.set_status("m1", "retired")
        assert registry.get_model("m1")["status"] == "retired"

    def test_set_status_not_found(self, registry: ModelRegistry):
        assert registry.set_status("nonexistent", "deployed") is False


class TestEvaluations:
    def test_add_evaluation(self, registry: ModelRegistry):
        registry.register("m1", {})
        registry.add_evaluation("m1", "test_set", {"accuracy": 0.95})
        model = registry.get_model("m1")
        assert len(model["evaluations"]) == 1
        assert model["evaluations"][0]["name"] == "test_set"
        assert model["evaluations"][0]["metrics"]["accuracy"] == 0.95

    def test_multiple_evaluations(self, registry: ModelRegistry):
        registry.register("m1", {})
        registry.add_evaluation("m1", "eval_1", {"score": 0.8})
        registry.add_evaluation("m1", "eval_2", {"score": 0.9})
        assert len(registry.get_model("m1")["evaluations"]) == 2


class TestQueries:
    def test_get_active(self, registry: ModelRegistry):
        registry.register("m1", {})
        registry.register("m2", {})
        registry.register("m3", {})
        registry.set_status("m2", "deployed")
        active = registry.get_active_models()
        assert len(active) == 1
        assert active[0]["model_id"] == "m2"

    def test_get_model_not_found(self, registry: ModelRegistry):
        assert registry.get_model("nonexistent") is None


class TestPersistence:
    def test_survives_reload(self, tmp_path):
        r1 = ModelRegistry(models_dir=str(tmp_path))
        r1.register("model_x", {"type": "autoencoder"})
        r1.set_status("model_x", "deployed")

        # Create a new registry from the same directory
        r2 = ModelRegistry(models_dir=str(tmp_path))
        model = r2.get_model("model_x")
        assert model is not None
        assert model["status"] == "deployed"
        assert model["metadata"]["type"] == "autoencoder"
