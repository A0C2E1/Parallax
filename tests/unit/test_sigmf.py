"""Tests for the SigMF recording implementation."""

from __future__ import annotations

import json

import numpy as np
import pytest

from services.shared.sigmf import SigMFAnnotation, SigMFCapture, SigMFGlobal, SigMFRecording


@pytest.fixture
def recording(tmp_path):
    """Create a SigMFRecording pointed at a temp directory."""
    return SigMFRecording(str(tmp_path / "test_capture"))


class TestCreateRecording:
    def test_create_recording(self, recording):
        recording.configure(
            sample_rate=2e6, center_freq=433.92e6, hw="HackRF One"
        )
        recording.start_recording()

        samples = (np.random.randn(1000) + 1j * np.random.randn(1000)).astype(np.complex64)
        recording.write_samples(samples)
        recording.stop_recording()

        assert recording.data_path.exists()
        assert recording.meta_path.exists()
        assert recording.data_path.stat().st_size > 0

    def test_metadata_structure(self, recording):
        recording.configure(sample_rate=2e6, center_freq=433.92e6)
        recording.start_recording()
        samples = np.zeros(100, dtype=np.complex64)
        recording.write_samples(samples)
        recording.stop_recording()

        with open(recording.meta_path) as f:
            meta = json.load(f)

        assert "global" in meta
        assert "captures" in meta
        assert "annotations" in meta
        assert meta["global"]["core:sample_rate"] == 2e6
        assert meta["global"]["core:datatype"] == "cf32_le"
        assert len(meta["captures"]) == 1
        assert meta["captures"][0]["core:frequency"] == 433.92e6


class TestWriteReadRoundtrip:
    def test_cf32_roundtrip(self, recording):
        recording.configure(sample_rate=2e6, center_freq=100e6, datatype="cf32_le")
        recording.start_recording()

        original = (np.random.randn(1000) + 1j * np.random.randn(1000)).astype(np.complex64)
        recording.write_samples(original)
        recording.stop_recording()

        loaded = SigMFRecording.load(str(recording.base_path))
        readback = loaded.read_samples()

        assert len(readback) == 1000
        np.testing.assert_allclose(readback.real, original.real, atol=1e-6)
        np.testing.assert_allclose(readback.imag, original.imag, atol=1e-6)

    def test_ci16_datatype(self, tmp_path):
        rec = SigMFRecording(str(tmp_path / "ci16_test"))
        rec.configure(sample_rate=1e6, center_freq=200e6, datatype="ci16_le")
        rec.start_recording()

        # ci16 maps [-1.0, 1.0] to int16 range — keep values well within bounds
        original = (np.random.uniform(-0.8, 0.8, 500) + 1j * np.random.uniform(-0.8, 0.8, 500)).astype(np.complex64)
        rec.write_samples(original)
        rec.stop_recording()

        loaded = SigMFRecording.load(str(rec.base_path))
        readback = loaded.read_samples()

        assert len(readback) == 500
        # ci16 loses precision — tolerance is larger (1/32767 ≈ 3e-5)
        np.testing.assert_allclose(readback.real, original.real, atol=0.001)
        np.testing.assert_allclose(readback.imag, original.imag, atol=0.001)


class TestAnnotations:
    def test_annotations_preserved(self, recording):
        recording.configure(sample_rate=2e6, center_freq=433.92e6)
        recording.start_recording()
        recording.write_samples(np.zeros(1000, dtype=np.complex64))

        recording.add_annotation(0, 500, "signal_a", description="Test signal A")
        recording.add_annotation(500, 300, "signal_b", confidence=0.9)
        recording.add_annotation(800, 200, "signal_c", protocol="LoRa")
        recording.stop_recording()

        loaded = SigMFRecording.load(str(recording.base_path))
        assert len(loaded.annotations) == 3
        assert loaded.annotations[0].core_label == "signal_a"
        assert loaded.annotations[1].core_label == "signal_b"
        assert loaded.annotations[2].core_label == "signal_c"


class TestLoadExisting:
    def test_load_metadata(self, recording):
        recording.configure(
            sample_rate=4e6,
            center_freq=868e6,
            hw="KrakenSDR ch0",
            node_id="kraken-01",
            purpose="monitoring",
        )
        recording.start_recording()
        recording.write_samples(np.zeros(100, dtype=np.complex64))
        recording.stop_recording()

        loaded = SigMFRecording.load(str(recording.base_path))
        assert loaded.global_meta.core_sample_rate == 4e6
        assert loaded.global_meta.core_hw == "KrakenSDR ch0"
        assert len(loaded.captures) == 1
        assert loaded.captures[0].core_frequency == 868e6
