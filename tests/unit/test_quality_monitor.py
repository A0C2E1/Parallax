"""Tests for the source data quality monitor."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services.sources.quality_monitor import SourceQualityMetrics, SourceQualityMonitor


@pytest.fixture
def monitor():
    return SourceQualityMonitor()


def _make_obs(source_type, confidence=0.7, lat=33.5, lon=35.5, signal_summary=None):
    class MockObs:
        def __init__(self):
            self.source_type = source_type
            self.confidence_raw = confidence
            self.lat = lat
            self.lon = lon
            self.timestamp_start = datetime.now(timezone.utc)
            self.signal_summary = signal_summary or {}
    return MockObs()


class TestSweepRecording:
    def test_record_success(self, monitor):
        monitor.record_sweep("api_acled", success=True, observation_count=50)
        m = monitor._metrics["api_acled"]
        assert m.sweeps_attempted == 1
        assert m.sweeps_succeeded == 1
        assert m.success_rate == 1.0

    def test_record_failure(self, monitor):
        monitor.record_sweep("api_acled", success=False, observation_count=0, error="timeout")
        m = monitor._metrics["api_acled"]
        assert m.sweeps_failed == 1
        assert m.last_error == "timeout"

    def test_mixed_success_rate(self, monitor):
        monitor.record_sweep("api_gdelt", success=True, observation_count=100)
        monitor.record_sweep("api_gdelt", success=True, observation_count=90)
        monitor.record_sweep("api_gdelt", success=False, observation_count=0)
        m = monitor._metrics["api_gdelt"]
        assert m.success_rate == pytest.approx(2 / 3, abs=0.01)


class TestHealthStatus:
    def test_healthy(self, monitor):
        for _ in range(10):
            monitor.record_sweep("api_acled", success=True, observation_count=50)
        obs = [_make_obs("api_acled") for _ in range(10)]
        monitor.analyze_observations("api_acled", obs)

        m = monitor._metrics["api_acled"]
        assert m.health_status == "healthy"

    def test_unhealthy(self, monitor):
        for _ in range(10):
            monitor.record_sweep("api_acled", success=False, observation_count=0)
        m = monitor._metrics["api_acled"]
        assert m.health_status == "unhealthy"

    def test_unknown_no_sweeps(self, monitor):
        m = SourceQualityMetrics(source_type="test")
        assert m.health_status == "unknown"


class TestConfidenceDistribution:
    def test_distribution_buckets(self, monitor):
        obs = [
            _make_obs("api_firms", confidence=0.1),
            _make_obs("api_firms", confidence=0.3),
            _make_obs("api_firms", confidence=0.5),
            _make_obs("api_firms", confidence=0.7),
            _make_obs("api_firms", confidence=0.9),
        ]
        monitor.analyze_observations("api_firms", obs)

        m = monitor._metrics["api_firms"]
        assert m.confidence_distribution["0.0-0.2"] == 1
        assert m.confidence_distribution["0.2-0.4"] == 1
        assert m.confidence_distribution["0.8-1.0"] == 1
        assert m.avg_confidence == pytest.approx(0.5, abs=0.01)


class TestSchemaCompliance:
    def test_compliant(self, monitor):
        obs = [_make_obs("api_acled", signal_summary={
            "event_type": "Battles", "fatalities": 0, "country": "Ukraine",
        })]
        monitor.analyze_observations("api_acled", obs)

        m = monitor._metrics["api_acled"]
        assert m.schema_compliance_pct == 1.0

    def test_non_compliant(self, monitor):
        obs = [
            _make_obs("api_acled", signal_summary={"event_type": "Battles"}),  # missing fields
            _make_obs("api_acled", signal_summary={
                "event_type": "X", "fatalities": 0, "country": "Y",
            }),  # complete
        ]
        monitor.analyze_observations("api_acled", obs)

        m = monitor._metrics["api_acled"]
        assert m.schema_compliance_pct == 0.5


class TestGeoCoverage:
    def test_full_coverage(self, monitor):
        obs = [_make_obs("api_gdelt", lat=33.0, lon=35.0) for _ in range(5)]
        monitor.analyze_observations("api_gdelt", obs)
        assert monitor._metrics["api_gdelt"].geo_coverage_pct == 1.0

    def test_partial_coverage(self, monitor):
        obs = [
            _make_obs("api_gdelt", lat=33.0, lon=35.0),
            _make_obs("api_gdelt", lat=None, lon=None),
        ]
        monitor.analyze_observations("api_gdelt", obs)
        assert monitor._metrics["api_gdelt"].geo_coverage_pct == 0.5


class TestVolumeTrend:
    def test_increasing(self, monitor):
        for count in [10, 12, 15, 20, 25, 30]:
            monitor.record_sweep("api_acled", success=True, observation_count=count)
        assert monitor._metrics["api_acled"].volume_trend == "increasing"

    def test_decreasing(self, monitor):
        for count in [100, 90, 80, 30, 10, 5]:
            monitor.record_sweep("api_acled", success=True, observation_count=count)
        assert monitor._metrics["api_acled"].volume_trend == "decreasing"

    def test_stable(self, monitor):
        for count in [50, 48, 52, 50, 51, 49]:
            monitor.record_sweep("api_acled", success=True, observation_count=count)
        assert monitor._metrics["api_acled"].volume_trend == "stable"


class TestMetricsSerialization:
    def test_get_all_metrics(self, monitor):
        monitor.record_sweep("api_acled", success=True, observation_count=50)
        metrics = monitor.get_all_metrics()
        assert "api_acled" in metrics
        assert "health_status" in metrics["api_acled"]
        assert "success_rate" in metrics["api_acled"]

    def test_health_summary(self, monitor):
        monitor.record_sweep("api_acled", success=True, observation_count=50)
        summary = monitor.get_health_summary()
        assert summary["total_sources"] == 1
        assert "sources" in summary
