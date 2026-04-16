"""Tests for the BaseSource abstract class and Crucix pattern compliance."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services.shared.schemas import ObservationCreate, SourceType
from services.sources.base import BaseSource


class ConcreteTestSource(BaseSource):
    """Minimal concrete implementation for testing."""

    source_type = SourceType.API_ACLED
    source_name = "test_source"

    async def fetch(self) -> list[ObservationCreate]:
        return [
            self._make_observation(
                timestamp_start=datetime.now(timezone.utc),
                lat=50.0,
                lon=30.0,
            )
        ]

    async def health_check(self) -> bool:
        return True


class TestBaseSourceAbstract:
    def test_cannot_instantiate_directly(self):
        """BaseSource is abstract — direct instantiation must fail."""
        with pytest.raises(TypeError, match="abstract"):
            BaseSource()

    def test_abstract_methods_exist(self):
        """fetch() and health_check() are declared as abstract."""
        assert hasattr(BaseSource, "fetch")
        assert hasattr(BaseSource, "health_check")
        assert getattr(BaseSource.fetch, "__isabstractmethod__", False)
        assert getattr(BaseSource.health_check, "__isabstractmethod__", False)


class TestMakeObservation:
    def test_sets_source_type_and_name(self):
        """_make_observation auto-fills source_type and source_name."""
        source = ConcreteTestSource()
        obs = source._make_observation(
            timestamp_start=datetime(2024, 1, 1, tzinfo=timezone.utc),
        )
        assert obs.source_type == SourceType.API_ACLED
        assert obs.source_name == "test_source"

    def test_allows_override_kwargs(self):
        """Additional kwargs are passed through to ObservationCreate."""
        source = ConcreteTestSource()
        obs = source._make_observation(
            timestamp_start=datetime(2024, 1, 1, tzinfo=timezone.utc),
            lat=48.8566,
            lon=2.3522,
            confidence_raw=0.9,
        )
        assert obs.lat == pytest.approx(48.8566)
        assert obs.confidence_raw == pytest.approx(0.9)

    def test_config_default(self):
        """Config defaults to empty dict when not provided."""
        source = ConcreteTestSource()
        assert source.config == {}

    def test_config_custom(self):
        """Config dict is stored on the source instance."""
        source = ConcreteTestSource(config={"api_key": "test123"})
        assert source.config["api_key"] == "test123"


class TestConcreteSource:
    @pytest.mark.asyncio
    async def test_fetch_returns_observations(self):
        source = ConcreteTestSource()
        results = await source.fetch()
        assert len(results) == 1
        assert results[0].source_type == SourceType.API_ACLED

    @pytest.mark.asyncio
    async def test_health_check(self):
        source = ConcreteTestSource()
        assert await source.health_check() is True
