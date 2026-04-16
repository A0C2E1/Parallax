"""Tests for the IQ recording replay service."""

from __future__ import annotations

import numpy as np
import pytest

from services.replay.iq_replay import IQReplayService
from services.shared.sigmf import SigMFRecording


def _create_test_recording(directory, name="test_recording", with_signal=True, n_samples=4096):
    """Helper to create a SigMF recording with known content."""
    rec = SigMFRecording(str(directory / name))
    rec.configure(
        sample_rate=2e6,
        center_freq=433.92e6,
        hw="TestSDR",
        node_id="test-01",
    )
    rec.start_recording()

    t = np.arange(n_samples) / 2e6
    noise = (np.random.randn(n_samples) + 1j * np.random.randn(n_samples)) * 0.001
    if with_signal:
        signal = 0.5 * np.exp(2j * np.pi * 200e3 * t)
        samples = noise + signal
    else:
        samples = noise

    rec.write_samples(samples.astype(np.complex64))
    return rec


class TestListRecordings:
    def test_finds_recordings(self, tmp_path):
        rec = _create_test_recording(tmp_path)
        rec.stop_recording()

        service = IQReplayService(archive_dir=str(tmp_path))
        listings = service.list_recordings()

        assert len(listings) == 1
        assert listings[0]["name"] == "test_recording"
        assert listings[0]["sample_rate"] == 2e6
        assert listings[0]["hw"] == "TestSDR"
        assert listings[0]["size_mb"] > 0

    def test_empty_dir(self, tmp_path):
        service = IQReplayService(archive_dir=str(tmp_path))
        assert service.list_recordings() == []

    def test_multiple_recordings(self, tmp_path):
        for i in range(3):
            rec = _create_test_recording(tmp_path, name=f"rec_{i}")
            rec.stop_recording()

        service = IQReplayService(archive_dir=str(tmp_path))
        assert len(service.list_recordings()) == 3


class TestReplay:
    @pytest.mark.asyncio
    async def test_replay_generates_observations(self, tmp_path):
        rec = _create_test_recording(tmp_path, n_samples=8192)
        rec.stop_recording()

        service = IQReplayService(archive_dir=str(tmp_path))
        observations = await service.replay(
            str(tmp_path / "test_recording"),
            segment_seconds=0.002,  # 4000 samples at 2 MHz
            speed=0,
        )

        assert len(observations) >= 1
        for obs in observations:
            assert obs.source_type.value == "sdr_hackrf"
            assert obs.source_name.startswith("replay_")
            assert obs.signal_summary["replay"] is True
            assert obs.signal_summary["source_recording"] == "test_recording"

    @pytest.mark.asyncio
    async def test_replay_detects_signal(self, tmp_path):
        rec = _create_test_recording(tmp_path, with_signal=True, n_samples=8192)
        rec.stop_recording()

        service = IQReplayService(archive_dir=str(tmp_path))
        observations = await service.replay(
            str(tmp_path / "test_recording"),
            segment_seconds=0.002,
            speed=0,
        )

        # At least some segments should detect the tone
        signal_obs = [
            o for o in observations
            if (o.signal_summary or {}).get("signals_detected", 0) > 0
        ]
        assert len(signal_obs) > 0

    @pytest.mark.asyncio
    async def test_replay_noise_only(self, tmp_path):
        rec = _create_test_recording(tmp_path, with_signal=False, n_samples=8192)
        rec.stop_recording()

        service = IQReplayService(archive_dir=str(tmp_path))
        observations = await service.replay(
            str(tmp_path / "test_recording"),
            segment_seconds=0.002,
            speed=0,
        )

        assert len(observations) >= 1
        # Noise-only: most segments should have low confidence
        for obs in observations:
            assert obs.confidence_raw <= 0.5


class TestReplayWithAnnotations:
    @pytest.mark.asyncio
    async def test_annotation_matching(self, tmp_path):
        rec = _create_test_recording(tmp_path, with_signal=True, n_samples=4096)
        rec.add_annotation(
            sample_start=0, sample_count=4096,
            label="test_signal", description="Known tone at 200kHz offset",
        )
        rec.stop_recording()

        service = IQReplayService(archive_dir=str(tmp_path))
        results = await service.replay_with_annotations(str(tmp_path / "test_recording"))

        assert len(results) == 1
        assert results[0]["annotation_label"] == "test_signal"
        assert results[0]["matched"] is True
        assert results[0]["signals_detected"] >= 1
