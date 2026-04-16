"""Tests for the CSI feature extraction pipeline."""

from __future__ import annotations

import numpy as np
import pytest

from services.normalization.csi_features import CSIFeatureExtractor, CSIFrame


@pytest.fixture
def extractor() -> CSIFeatureExtractor:
    return CSIFeatureExtractor(window_size=50, num_subcarriers=16)


def _make_frame(
    node_id: str = "test-01",
    nsub: int = 16,
    amp_base: float = 20.0,
    amp_noise: float = 0.0,
    rssi: int = -45,
) -> CSIFrame:
    rng = np.random.RandomState(42)
    return CSIFrame(
        node_id=node_id,
        timestamp_us=0,
        num_subcarriers=nsub,
        amplitudes=np.full(nsub, amp_base, dtype=np.float32)
        + rng.randn(nsub).astype(np.float32) * amp_noise,
        phases=np.linspace(0, np.pi, nsub, dtype=np.float32),
        rssi=rssi,
        noise_floor=-90,
    )


def _make_window(n: int = 50, amp_noise: float = 0.0, nsub: int = 16) -> list[CSIFrame]:
    rng = np.random.RandomState(0)
    frames = []
    for i in range(n):
        frames.append(
            CSIFrame(
                node_id="test-01",
                timestamp_us=i * 100_000,
                num_subcarriers=nsub,
                amplitudes=np.full(nsub, 20.0, dtype=np.float32)
                + rng.randn(nsub).astype(np.float32) * amp_noise,
                phases=np.linspace(0, np.pi, nsub, dtype=np.float32)
                + rng.randn(nsub).astype(np.float32) * 0.01,
                rssi=-45,
                noise_floor=-90,
            )
        )
    return frames


class TestParseObservation:
    def test_with_arrays(self, extractor: CSIFeatureExtractor):
        ss = {
            "node_id": "csi-01",
            "timestamp_us": 12345,
            "num_subcarriers": 8,
            "amplitudes": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0],
            "phases": [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8],
            "rssi": -50,
            "noise_floor": -85,
        }
        frame = extractor.parse_observation_to_frame(ss)
        assert frame is not None
        assert frame.node_id == "csi-01"
        assert frame.num_subcarriers == 8
        assert len(frame.amplitudes) == 8

    def test_summary_only(self, extractor: CSIFeatureExtractor):
        ss = {"node_id": "x", "mean_amplitude": 15.0, "rssi": -40, "noise_floor": -80}
        frame = extractor.parse_observation_to_frame(ss)
        assert frame is not None
        assert np.all(frame.amplitudes == 15.0)


class TestFrameFeatures:
    def test_shape(self, extractor: CSIFeatureExtractor):
        frame = _make_frame(nsub=16)
        feats = extractor.extract_frame_features(frame)
        assert feats.shape == (extractor.FRAME_FEATURES,)
        assert feats.dtype == np.float32


class TestTemporalFeatures:
    def test_shape(self, extractor: CSIFeatureExtractor):
        window = _make_window(50, amp_noise=0.5, nsub=16)
        feats = extractor.extract_temporal_features(window)
        assert feats.shape == (extractor.TEMPORAL_FEATURES,)

    def test_presence_indicator(self, extractor: CSIFeatureExtractor):
        empty = _make_window(50, amp_noise=0.01, nsub=16)
        present = _make_window(50, amp_noise=5.0, nsub=16)

        empty_feat = extractor.extract_temporal_features(empty)
        present_feat = extractor.extract_temporal_features(present)

        # Mean temporal variance (feature[0]) should be much higher for "present"
        assert present_feat[0] > empty_feat[0] * 5

    def test_short_window(self, extractor: CSIFeatureExtractor):
        feats = extractor.extract_temporal_features([_make_frame()])
        assert np.all(feats == 0)


class TestCorrelationFeatures:
    def test_shape(self, extractor: CSIFeatureExtractor):
        window = _make_window(20, amp_noise=1.0, nsub=16)
        feats = extractor.extract_correlation_features(window)
        assert feats.shape == (extractor.CORRELATION_FEATURES,)


class TestFingerprintFeatures:
    def test_baseline_set(self, extractor: CSIFeatureExtractor):
        window = _make_window(20, amp_noise=0.1, nsub=16)
        feats = extractor.extract_fingerprint_features(window, "node-A")
        assert feats.shape == (extractor.FINGERPRINT_FEATURES,)
        assert "node-A" in extractor._baselines

    def test_deviation_detected(self, extractor: CSIFeatureExtractor):
        baseline_window = _make_window(20, amp_noise=0.1, nsub=16)
        extractor.extract_fingerprint_features(baseline_window, "node-B")

        # Shifted amplitudes → deviation should be non-zero
        shifted = []
        for f in baseline_window:
            shifted.append(
                CSIFrame(
                    node_id=f.node_id,
                    timestamp_us=f.timestamp_us,
                    num_subcarriers=f.num_subcarriers,
                    amplitudes=f.amplitudes + 10.0,
                    phases=f.phases,
                    rssi=f.rssi,
                    noise_floor=f.noise_floor,
                )
            )

        feats = extractor.extract_fingerprint_features(shifted, "node-B")
        # Feature[0] = mean absolute deviation from baseline
        assert feats[0] > 5.0


class TestExtractAll:
    def test_total_shape(self, extractor: CSIFeatureExtractor):
        window = _make_window(50, amp_noise=1.0, nsub=16)
        vec = extractor.extract_all(window, "node-X")
        assert vec.shape == (extractor.TOTAL_FEATURES,)

    def test_empty_window(self, extractor: CSIFeatureExtractor):
        vec = extractor.extract_all([], "node-Y")
        assert vec.shape == (extractor.TOTAL_FEATURES,)
        assert np.all(vec == 0)


class TestBaselineManagement:
    def test_update_ema(self, extractor: CSIFeatureExtractor):
        w1 = _make_window(20, amp_noise=0.1, nsub=16)
        extractor.update_baseline("n1", w1, alpha=1.0)
        bl1 = extractor._baselines["n1"].copy()

        w2 = _make_window(20, amp_noise=0.1, nsub=16)
        for f in w2:
            f.amplitudes += 5.0
        extractor.update_baseline("n1", w2, alpha=0.5)
        bl2 = extractor._baselines["n1"]

        # After EMA update, baseline should shift toward new data
        assert np.mean(bl2) > np.mean(bl1)

    def test_save_load(self, extractor: CSIFeatureExtractor, tmp_path):
        w = _make_window(20, nsub=16)
        extractor.update_baseline("n1", w)

        path = str(tmp_path / "bl.npz")
        extractor.save_baselines(path)

        ext2 = CSIFeatureExtractor(num_subcarriers=16)
        ext2.load_baselines(path)
        assert "n1" in ext2._baselines
        assert np.allclose(extractor._baselines["n1"], ext2._baselines["n1"])
