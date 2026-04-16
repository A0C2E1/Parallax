"""Tests for the RF feature extraction pipeline."""

from __future__ import annotations

import numpy as np
import pytest

from services.normalization.rf_features import RFFeatureExtractor, RFFeatures


@pytest.fixture
def extractor():
    return RFFeatureExtractor(sample_rate=2e6, fft_size=1024, signal_threshold_db=10.0)


def _white_noise(n: int, power: float = 0.01) -> np.ndarray:
    """Generate complex white Gaussian noise."""
    return (np.random.randn(n) + 1j * np.random.randn(n)) * power


def _cw_tone(n: int, freq_offset: float, sample_rate: float, amplitude: float = 0.5) -> np.ndarray:
    """Generate a continuous wave (single tone) at a frequency offset."""
    t = np.arange(n) / sample_rate
    return amplitude * np.exp(2j * np.pi * freq_offset * t)


class TestNoiseOnly:
    def test_low_snr(self, extractor):
        samples = _white_noise(8192)
        features = extractor.extract(samples)

        assert features.snr_db < 15.0
        assert features.n_signals_detected == 0

    def test_spectral_flatness_near_one(self, extractor):
        samples = _white_noise(8192)
        features = extractor.extract(samples)

        # White noise should be spectrally flat
        assert features.spectral_flatness > 0.5


class TestSingleTone:
    def test_signal_detected(self, extractor):
        noise = _white_noise(8192, power=0.001)
        tone = _cw_tone(8192, freq_offset=200e3, sample_rate=2e6, amplitude=0.5)
        samples = noise + tone

        features = extractor.extract(samples, center_freq=433.92e6)

        assert features.n_signals_detected >= 1
        assert features.snr_db > 10.0

    def test_peak_frequency_near_tone(self, extractor):
        noise = _white_noise(8192, power=0.001)
        offset = 300e3
        tone = _cw_tone(8192, freq_offset=offset, sample_rate=2e6, amplitude=0.5)
        center = 100e6
        samples = noise + tone

        features = extractor.extract(samples, center_freq=center)

        expected_peak = center + offset
        # Peak should be within one FFT bin width
        bin_width = 2e6 / 1024
        assert abs(features.peak_frequency_hz - expected_peak) < bin_width * 2

    def test_spectral_flatness_low(self, extractor):
        noise = _white_noise(8192, power=0.001)
        tone = _cw_tone(8192, freq_offset=0, sample_rate=2e6, amplitude=1.0)
        samples = noise + tone

        features = extractor.extract(samples)

        assert features.spectral_flatness < 0.3


class TestTwoSignals:
    def test_two_signals_detected(self, extractor):
        noise = _white_noise(8192, power=0.001)
        tone_a = _cw_tone(8192, freq_offset=-400e3, sample_rate=2e6, amplitude=0.4)
        tone_b = _cw_tone(8192, freq_offset=400e3, sample_rate=2e6, amplitude=0.4)
        samples = noise + tone_a + tone_b

        features = extractor.extract(samples)

        assert features.n_signals_detected >= 2


class TestPSDShape:
    def test_psd_length(self, extractor):
        samples = _white_noise(4096)
        features = extractor.extract(samples)

        assert features.psd_db is not None
        assert len(features.psd_db) == extractor.fft_size
        assert features.freq_axis_hz is not None
        assert len(features.freq_axis_hz) == extractor.fft_size


class TestFeatureVector:
    def test_vector_shape(self, extractor):
        samples = _white_noise(4096)
        features = extractor.extract(samples)
        vec = extractor.to_vector(features)

        assert vec.shape == (RFFeatureExtractor.FEATURE_VECTOR_LENGTH,)
        assert vec.dtype == np.float32

    def test_vector_finite(self, extractor):
        samples = _white_noise(4096)
        features = extractor.extract(samples)
        vec = extractor.to_vector(features)

        assert np.all(np.isfinite(vec))


class TestNoiseFloor:
    def test_noise_floor_range(self, extractor):
        # Known noise power → predictable noise floor
        samples = _white_noise(8192, power=0.01)
        features = extractor.extract(samples)

        # Noise floor should be negative dBm and reasonable
        assert -120 < features.noise_floor_dbm < -20


class TestEmptySamples:
    def test_too_few_samples(self, extractor):
        samples = _white_noise(100)  # less than fft_size=1024
        features = extractor.extract(samples)

        assert features.total_power_dbm == -100
        assert features.n_signals_detected == 0
        assert features.psd_db is None
