"""Tests for the HackRF One source module."""

from __future__ import annotations

import numpy as np
import pytest

from services.sources.hackrf import HackRFSource


@pytest.fixture
def hackrf(tmp_path):
    return HackRFSource(config={
        "archive_dir": str(tmp_path / "archive"),
        "sample_rate": 2e6,
    })


class TestSyntheticMode:
    def test_hardware_not_detected(self, hackrf):
        assert hackrf.hardware_available is False

    def test_synthetic_data_generated(self, hackrf):
        scan = {"center_freq": 433.92e6, "bandwidth": 2e6, "label": "test", "dwell_seconds": 1}
        samples = hackrf._generate_synthetic(scan)

        assert isinstance(samples, np.ndarray)
        assert np.iscomplexobj(samples)
        assert len(samples) == int(2e6 * 1)

    @pytest.mark.asyncio
    async def test_fetch_returns_observations(self, hackrf):
        # Use minimal scan plan for speed
        hackrf.scan_plan = [
            {"center_freq": 433.92e6, "bandwidth": 2e6, "label": "test", "dwell_seconds": 0.1},
        ]
        observations = await hackrf.fetch()

        # At minimum, a baseline observation per scan point
        assert len(observations) >= 1
        assert observations[0].source_type.value == "sdr_hackrf"
        assert observations[0].source_name == "hackrf_one"


class TestScanPlan:
    def test_default_scan_plan_entries(self, hackrf):
        assert len(hackrf.scan_plan) == len(HackRFSource.DEFAULT_SCAN_PLAN)

        freqs = [s["center_freq"] for s in hackrf.scan_plan]
        assert 433.92e6 in freqs
        assert 1090e6 in freqs
        assert 1575.42e6 in freqs

    def test_custom_scan_plan(self, tmp_path):
        custom_plan = [{"center_freq": 100e6, "bandwidth": 1e6, "label": "custom", "dwell_seconds": 2}]
        source = HackRFSource(config={
            "scan_plan": custom_plan,
            "archive_dir": str(tmp_path),
        })
        assert len(source.scan_plan) == 1
        assert source.scan_plan[0]["center_freq"] == 100e6


class TestObservationCreation:
    def test_features_to_observation(self, hackrf):
        from services.normalization.rf_features import RFFeatureExtractor

        scan = {"center_freq": 433.92e6, "bandwidth": 2e6, "label": "ISM 433", "dwell_seconds": 1}
        samples = hackrf._generate_synthetic(scan)
        features = hackrf.rf_extractor.extract(samples, center_freq=scan["center_freq"])

        obs = hackrf._features_to_observation(features, scan)

        assert obs.source_type.value == "sdr_hackrf"
        assert obs.signal_summary["scan_label"] == "ISM 433"
        assert obs.signal_summary["center_frequency_hz"] == 433.92e6
        assert "peak_power_dbm" in obs.signal_summary
        assert "snr_db" in obs.signal_summary
        assert 0.0 <= obs.confidence_raw <= 1.0

    def test_baseline_observation(self, hackrf):
        scan = {"center_freq": 433.92e6, "bandwidth": 2e6, "label": "ISM 433", "dwell_seconds": 1}
        samples = hackrf._generate_synthetic(scan)
        features = hackrf.rf_extractor.extract(samples, center_freq=scan["center_freq"])

        obs = hackrf._baseline_observation(features, scan)

        assert obs.signal_summary["observation_type"] == "spectrum_baseline"
        assert obs.confidence_raw == 0.3
        assert "noise_floor_dbm" in obs.signal_summary


class TestArchive:
    def test_sigmf_archive_created(self, hackrf, tmp_path):
        from services.normalization.rf_features import RFFeatures

        scan = {"center_freq": 433.92e6, "bandwidth": 2e6, "label": "test", "dwell_seconds": 0.5}
        samples = hackrf._generate_synthetic(scan)
        features = hackrf.rf_extractor.extract(samples, center_freq=scan["center_freq"])

        hackrf._archive_capture(samples, scan, features)

        archive_dir = tmp_path / "archive"
        meta_files = list(archive_dir.glob("*.sigmf-meta"))
        data_files = list(archive_dir.glob("*.sigmf-data"))

        assert len(meta_files) == 1
        assert len(data_files) == 1
        assert data_files[0].stat().st_size > 0


class TestHealthCheck:
    @pytest.mark.asyncio
    async def test_always_healthy(self, hackrf):
        assert await hackrf.health_check() is True
