"""RF feature extraction from wideband IQ captures.

Extracts features for anomaly detection and signal identification:
- Power Spectral Density (PSD): frequency-domain power distribution
- Waterfall statistics: time-frequency energy patterns
- Signal detection: energy thresholds for occupied bandwidth segments
- Modulation features: instantaneous frequency, phase, amplitude statistics
- Spectral shape: bandwidth, center frequency, roll-off characteristics
"""

import numpy as np
import logging
from dataclasses import dataclass


@dataclass
class RFFeatures:
    """Extracted RF features from an IQ capture segment."""
    # Spectral features
    total_power_dbm: float
    peak_power_dbm: float
    peak_frequency_hz: float
    occupied_bandwidth_hz: float
    spectral_centroid_hz: float
    spectral_flatness: float  # 0=tonal, 1=noise-like
    spectral_rolloff_hz: float  # frequency below which 85% of energy is concentrated

    # Power distribution
    mean_power_dbm: float
    power_variance: float
    power_kurtosis: float
    noise_floor_dbm: float
    snr_db: float

    # Temporal features (from amplitude envelope)
    amplitude_mean: float
    amplitude_variance: float
    amplitude_crest_factor: float  # peak/rms ratio
    zero_crossing_rate: float

    # Signal detection
    n_signals_detected: int
    strongest_signal_freq_hz: float
    strongest_signal_bw_hz: float

    # PSD array (for visualization and detailed analysis)
    psd_db: np.ndarray | None = None
    freq_axis_hz: np.ndarray | None = None


class RFFeatureExtractor:
    """Extracts RF features from IQ sample data."""

    # Feature vector length (excluding PSD array)
    FEATURE_VECTOR_LENGTH = 20

    def __init__(self, sample_rate: float = 2e6, fft_size: int = 1024,
                 signal_threshold_db: float = 10.0):
        """
        Args:
            sample_rate: Sample rate of IQ data in Hz.
            fft_size: FFT size for spectral analysis.
            signal_threshold_db: dB above noise floor to detect a signal.
        """
        self.sample_rate = sample_rate
        self.fft_size = fft_size
        self.signal_threshold = signal_threshold_db
        self.logger = logging.getLogger("rf_features")

    def extract(self, iq_samples: np.ndarray, center_freq: float = 0.0) -> RFFeatures:
        """Extract features from a segment of IQ samples.

        Args:
            iq_samples: Complex numpy array of IQ samples.
            center_freq: Center frequency of the capture in Hz.
        """
        if len(iq_samples) < self.fft_size:
            return self._empty_features()

        # Compute PSD using Welch's method
        psd_db, freq_axis = self._compute_psd(iq_samples, center_freq)

        # Spectral features
        psd_linear = 10 ** (psd_db / 10)
        total_power = np.sum(psd_linear)
        total_power_dbm = 10 * np.log10(total_power + 1e-20)

        peak_idx = np.argmax(psd_db)
        peak_power_dbm = float(psd_db[peak_idx])
        peak_freq = float(freq_axis[peak_idx])

        # Noise floor estimation (median of PSD)
        noise_floor = float(np.median(psd_db))

        # SNR
        snr = peak_power_dbm - noise_floor

        # Spectral centroid
        psd_norm = psd_linear / (total_power + 1e-20)
        spectral_centroid = float(np.sum(freq_axis * psd_norm))

        # Spectral flatness (geometric mean / arithmetic mean of PSD)
        log_mean = np.mean(np.log(psd_linear + 1e-20))
        arith_mean = np.mean(psd_linear)
        spectral_flatness = float(np.exp(log_mean) / (arith_mean + 1e-20))
        spectral_flatness = max(0.0, min(1.0, spectral_flatness))

        # Spectral rolloff (85% energy)
        cumulative_energy = np.cumsum(psd_linear)
        rolloff_idx = np.searchsorted(cumulative_energy, 0.85 * total_power)
        spectral_rolloff = float(freq_axis[min(rolloff_idx, len(freq_axis) - 1)])

        # Occupied bandwidth (range where PSD > noise_floor + 3dB)
        occupied_mask = psd_db > (noise_floor + 3.0)
        if np.any(occupied_mask):
            occupied_indices = np.where(occupied_mask)[0]
            occupied_bw = float(freq_axis[occupied_indices[-1]] - freq_axis[occupied_indices[0]])
        else:
            occupied_bw = 0.0

        # Temporal features from amplitude envelope
        amplitude = np.abs(iq_samples)
        amp_mean = float(np.mean(amplitude))
        amp_var = float(np.var(amplitude))
        rms = float(np.sqrt(np.mean(amplitude ** 2)))
        crest_factor = float(np.max(amplitude) / (rms + 1e-20))

        # Zero crossing rate (of real part)
        real_part = iq_samples.real
        zero_crossings = np.sum(np.abs(np.diff(np.sign(real_part))) > 0)
        zcr = float(zero_crossings / len(real_part))

        # Power distribution
        power_samples = amplitude ** 2
        power_db = 10 * np.log10(power_samples + 1e-20)
        power_var = float(np.var(power_db))
        power_kurt = float(self._kurtosis(power_db))

        # Signal detection
        signals = self._detect_signals(psd_db, freq_axis, noise_floor)

        strongest_freq = signals[0]["center_freq"] if signals else 0.0
        strongest_bw = signals[0]["bandwidth"] if signals else 0.0

        return RFFeatures(
            total_power_dbm=round(total_power_dbm, 2),
            peak_power_dbm=round(peak_power_dbm, 2),
            peak_frequency_hz=round(peak_freq, 0),
            occupied_bandwidth_hz=round(occupied_bw, 0),
            spectral_centroid_hz=round(spectral_centroid, 0),
            spectral_flatness=round(spectral_flatness, 4),
            spectral_rolloff_hz=round(spectral_rolloff, 0),
            mean_power_dbm=round(float(np.mean(power_db)), 2),
            power_variance=round(power_var, 4),
            power_kurtosis=round(power_kurt, 4),
            noise_floor_dbm=round(noise_floor, 2),
            snr_db=round(snr, 2),
            amplitude_mean=round(amp_mean, 6),
            amplitude_variance=round(amp_var, 6),
            amplitude_crest_factor=round(crest_factor, 4),
            zero_crossing_rate=round(zcr, 6),
            n_signals_detected=len(signals),
            strongest_signal_freq_hz=round(strongest_freq, 0),
            strongest_signal_bw_hz=round(strongest_bw, 0),
            psd_db=psd_db,
            freq_axis_hz=freq_axis,
        )

    def to_vector(self, features: RFFeatures) -> np.ndarray:
        """Convert RFFeatures to a fixed-length numeric vector (excluding PSD array)."""
        return np.array([
            features.total_power_dbm / -100,
            features.peak_power_dbm / -100,
            features.peak_frequency_hz / self.sample_rate,
            features.occupied_bandwidth_hz / self.sample_rate,
            features.spectral_centroid_hz / self.sample_rate,
            features.spectral_flatness,
            features.spectral_rolloff_hz / self.sample_rate,
            features.mean_power_dbm / -100,
            features.power_variance / 100,
            features.power_kurtosis / 10,
            features.noise_floor_dbm / -100,
            features.snr_db / 40,
            features.amplitude_mean,
            features.amplitude_variance,
            features.amplitude_crest_factor / 10,
            features.zero_crossing_rate,
            features.n_signals_detected / 10,
            features.strongest_signal_freq_hz / self.sample_rate,
            features.strongest_signal_bw_hz / self.sample_rate,
            1.0,  # has_rf_data flag
        ], dtype=np.float32)

    def _compute_psd(self, iq_samples, center_freq) -> tuple[np.ndarray, np.ndarray]:
        """Compute PSD using Welch's method."""
        n_segments = max(1, len(iq_samples) // self.fft_size)
        psd_accumulator = np.zeros(self.fft_size)

        window = np.hanning(self.fft_size)

        for i in range(n_segments):
            segment = iq_samples[i * self.fft_size : (i + 1) * self.fft_size]
            if len(segment) < self.fft_size:
                break
            windowed = segment * window
            spectrum = np.fft.fftshift(np.fft.fft(windowed, self.fft_size))
            psd_accumulator += np.abs(spectrum) ** 2

        psd_accumulator /= n_segments
        psd_db = 10 * np.log10(psd_accumulator / (self.fft_size ** 2) + 1e-20)

        freq_axis = np.fft.fftshift(np.fft.fftfreq(self.fft_size, 1.0 / self.sample_rate))
        freq_axis += center_freq

        return psd_db, freq_axis

    def _detect_signals(self, psd_db, freq_axis, noise_floor) -> list[dict]:
        """Detect signals above noise floor + threshold."""
        mask = psd_db > (noise_floor + self.signal_threshold)

        if not np.any(mask):
            return []

        # Find contiguous regions
        signals = []
        in_signal = False
        start_idx = 0

        for i in range(len(mask)):
            if mask[i] and not in_signal:
                in_signal = True
                start_idx = i
            elif not mask[i] and in_signal:
                in_signal = False
                signals.append(self._characterize_signal(psd_db, freq_axis, start_idx, i))

        if in_signal:
            signals.append(self._characterize_signal(psd_db, freq_axis, start_idx, len(mask)))

        signals.sort(key=lambda s: s["peak_power"], reverse=True)
        return signals

    def _characterize_signal(self, psd_db, freq_axis, start, end) -> dict:
        segment = psd_db[start:end]
        freqs = freq_axis[start:end]
        peak_idx = np.argmax(segment)
        return {
            "center_freq": float(freqs[peak_idx]),
            "bandwidth": float(freqs[-1] - freqs[0]) if len(freqs) > 1 else 0,
            "peak_power": float(segment[peak_idx]),
            "start_freq": float(freqs[0]),
            "end_freq": float(freqs[-1]),
        }

    def _kurtosis(self, arr):
        m = np.mean(arr)
        s = np.std(arr)
        if s < 1e-8:
            return 0.0
        return float(np.mean(((arr - m) / s) ** 4) - 3.0)

    def _empty_features(self) -> RFFeatures:
        return RFFeatures(
            total_power_dbm=-100, peak_power_dbm=-100, peak_frequency_hz=0,
            occupied_bandwidth_hz=0, spectral_centroid_hz=0, spectral_flatness=0,
            spectral_rolloff_hz=0, mean_power_dbm=-100, power_variance=0,
            power_kurtosis=0, noise_floor_dbm=-100, snr_db=0,
            amplitude_mean=0, amplitude_variance=0, amplitude_crest_factor=0,
            zero_crossing_rate=0, n_signals_detected=0, strongest_signal_freq_hz=0,
            strongest_signal_bw_hz=0,
        )
