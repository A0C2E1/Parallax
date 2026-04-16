"""Tests for the Redis observation consumer."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services.api.redis_consumer import _parse_observation


class TestParseRedisObservation:
    def test_csi_observation(self):
        data = {
            "source_name": "esp32_csi_01",
            "timestamp_start": "2024-06-15T12:00:00+00:00",
            "lat": None,
            "lon": None,
            "signal_summary": {
                "rssi": -45,
                "num_subcarriers": 56,
                "mean_amplitude": 15.2,
            },
            "confidence_raw": 0.7,
        }
        obs = _parse_observation(data, "observations:queue:wifi_csi")
        assert obs is not None
        assert obs.source_type.value == "wifi_csi"
        assert obs.source_name == "esp32_csi_01"

    def test_flipper_observation(self):
        data = {
            "source_name": "flipper_zero_01",
            "timestamp_start": "2024-06-15T12:00:00+00:00",
            "lat": 50.45,
            "lon": 30.52,
            "signal_summary": {
                "frequency_hz": 433920000,
                "signal_strength_dbm": -65,
            },
            "confidence_raw": 0.6,
        }
        obs = _parse_observation(data, "observations:queue:rf_flipper")
        assert obs is not None
        assert obs.source_type.value == "rf_flipper"
        assert obs.lat == pytest.approx(50.45)

    def test_unknown_queue(self):
        data = {
            "source_name": "test",
            "timestamp_start": "2024-06-15T12:00:00+00:00",
        }
        obs = _parse_observation(data, "observations:queue:unknown")
        assert obs is not None
        assert obs.source_type.value == "api_external"

    def test_missing_timestamp(self):
        data = {"source_name": "test"}
        obs = _parse_observation(data, "observations:queue:wifi_csi")
        assert obs is not None
        assert obs.timestamp_start is not None  # defaults to now

    def test_invalid_data(self):
        obs = _parse_observation({}, "observations:queue:wifi_csi")
        assert obs is not None  # should still create with defaults


class TestConsumerStats:
    def test_initial_stats(self):
        from services.api.redis_consumer import RedisObservationConsumer

        consumer = RedisObservationConsumer()
        stats = consumer.get_stats()
        assert stats["consumed"] == 0
        assert stats["persisted"] == 0
        assert stats["errors"] == 0
