"""Specialised WiFi CSI feature extraction pipeline.

Converts raw CSI subcarrier data (amplitude + phase arrays from ESP32-S3
nodes) into ML-ready feature vectors for:

* Presence detection (human body causes CSI amplitude variance)
* Motion anomaly (periodic CSI changes → gait / movement)
* Environment fingerprinting (steady-state CSI encodes room geometry)

The science is validated by CMU research (arXiv:2301.00250).
We implement practical Tier 1–3 features, not full DensePose.

Feature families:

1. **Amplitude statistics** (per-frame, 24 features)
2. **Temporal evolution** (sliding window, 20 features)
3. **Subcarrier correlation** (eigenvalue spectrum, 12 features)
4. **Environment fingerprint** (baseline deviation, 16 features)

Total: 72 features per extraction window.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np

logger = logging.getLogger("csi_features")


# ======================================================================
# CSI frame dataclass
# ======================================================================


@dataclass
class CSIFrame:
    """Parsed CSI frame from a single ESP32-S3 observation."""

    node_id: str
    timestamp_us: int
    num_subcarriers: int
    amplitudes: np.ndarray  # (num_subcarriers,)
    phases: np.ndarray  # (num_subcarriers,)
    rssi: int
    noise_floor: int

    @property
    def snr_db(self) -> int:
        return self.rssi - self.noise_floor


# ======================================================================
# Extractor
# ======================================================================


class CSIFeatureExtractor:
    """Extract ML features from WiFi CSI data."""

    FRAME_FEATURES = 24
    TEMPORAL_FEATURES = 20
    CORRELATION_FEATURES = 12
    FINGERPRINT_FEATURES = 16
    TOTAL_FEATURES = (
        FRAME_FEATURES
        + TEMPORAL_FEATURES
        + CORRELATION_FEATURES
        + FINGERPRINT_FEATURES
    )

    def __init__(
        self, window_size: int = 50, num_subcarriers: int = 56
    ) -> None:
        self.window_size = window_size
        self.num_subcarriers = num_subcarriers
        self._baselines: dict[str, np.ndarray] = {}
        self._baseline_counts: dict[str, int] = {}

    # ------------------------------------------------------------------
    # Observation → Frame
    # ------------------------------------------------------------------

    def parse_observation_to_frame(
        self, signal_summary: dict
    ) -> CSIFrame | None:
        """Convert an observation's ``signal_summary`` to a CSIFrame."""
        try:
            amps = signal_summary.get("amplitudes") or signal_summary.get(
                "amplitude_array"
            )
            phases = signal_summary.get("phases") or signal_summary.get(
                "phase_array"
            )

            nsub = int(
                signal_summary.get("num_subcarriers", self.num_subcarriers)
            )
            node = signal_summary.get("node_id", "unknown")
            ts = int(signal_summary.get("timestamp_us", 0))
            rssi = int(signal_summary.get("rssi", -70))
            nf = int(signal_summary.get("noise_floor", -90))

            if amps is None:
                amps = np.full(
                    nsub,
                    signal_summary.get("mean_amplitude", 0),
                    dtype=np.float32,
                )
                phases = np.full(
                    nsub,
                    signal_summary.get("mean_phase", 0),
                    dtype=np.float32,
                )
            else:
                amps = np.asarray(amps, dtype=np.float32)
                phases = np.asarray(phases, dtype=np.float32)

            return CSIFrame(
                node_id=node,
                timestamp_us=ts,
                num_subcarriers=len(amps),
                amplitudes=amps,
                phases=phases,
                rssi=rssi,
                noise_floor=nf,
            )
        except Exception as exc:
            logger.debug("Frame parse error: %s", exc)
            return None

    # ------------------------------------------------------------------
    # 1. Per-frame amplitude / phase features
    # ------------------------------------------------------------------

    def extract_frame_features(self, frame: CSIFrame) -> np.ndarray:
        """Extract features from a single CSI frame → ``(24,)``."""
        amp = frame.amplitudes
        phase = frame.phases
        mid = len(amp) // 2

        feats = np.zeros(self.FRAME_FEATURES, dtype=np.float32)
        feats[0] = np.mean(amp)
        feats[1] = np.var(amp)
        feats[2] = np.std(amp)
        feats[3] = np.min(amp)
        feats[4] = np.max(amp)
        feats[5] = feats[4] - feats[3]  # range
        feats[6] = _skewness(amp)
        feats[7] = _kurtosis(amp)
        feats[8] = np.percentile(amp, 25)
        feats[9] = np.percentile(amp, 50)
        feats[10] = np.percentile(amp, 75)
        feats[11] = np.mean(amp[mid:]) / (np.mean(amp[:mid]) + 1e-6)
        feats[12] = np.mean(phase)
        feats[13] = np.var(phase)
        feats[14] = _phase_linearity(phase)
        feats[15] = _phase_slope(phase)
        feats[16] = frame.rssi / -100.0
        feats[17] = frame.noise_floor / -100.0
        feats[18] = frame.snr_db / 40.0
        feats[19] = float(np.sum(amp < feats[0] * 0.1))
        feats[20] = float(np.sum(amp > feats[0] * 2.0))
        feats[21] = feats[2] / (feats[0] + 1e-6)  # CV
        feats[22] = float(np.mean(np.abs(np.diff(amp))))
        feats[23] = float(np.std(np.diff(amp)))
        return feats

    # ------------------------------------------------------------------
    # 2. Temporal features (sliding window)
    # ------------------------------------------------------------------

    def extract_temporal_features(
        self, frames: list[CSIFrame]
    ) -> np.ndarray:
        """Temporal amplitude / phase evolution → ``(20,)``.

        The mean temporal variance across subcarriers is the **primary
        indicator of human presence** in the CSI sensing literature.
        """
        feats = np.zeros(self.TEMPORAL_FEATURES, dtype=np.float32)

        amp_mat = _build_matrix(frames, self.num_subcarriers, "amplitudes")
        if amp_mat.shape[0] < 3:
            return feats

        phase_mat = _build_matrix(frames, self.num_subcarriers, "phases")
        t_var = np.var(amp_mat, axis=0)

        feats[0] = np.mean(t_var)
        feats[1] = np.max(t_var)
        feats[2] = np.std(t_var)
        feats[3] = np.median(t_var)
        feats[4] = np.mean(np.std(amp_mat, axis=0))
        feats[5] = np.mean(np.diff(amp_mat, axis=0) ** 2)

        pdiff = np.diff(phase_mat, axis=0)
        feats[6] = np.mean(np.abs(pdiff))
        feats[7] = np.std(pdiff.ravel())
        feats[8] = np.var(pdiff.ravel())

        feats[9] = _temporal_autocorr(amp_mat, 1)
        feats[10] = _temporal_autocorr(amp_mat, 5)
        feats[11] = _temporal_autocorr(amp_mat, 10)

        feats[12] = np.mean(amp_mat ** 2)
        feats[13] = np.var(np.mean(amp_mat ** 2, axis=1))

        fdiff = np.diff(amp_mat, axis=0)
        feats[14] = np.mean(np.abs(fdiff))
        feats[15] = np.max(np.abs(fdiff))
        feats[16] = np.std(fdiff.ravel())

        rssi_arr = np.array([f.rssi for f in frames], dtype=np.float32)
        feats[17] = np.std(rssi_arr) / 10.0
        feats[18] = np.mean(np.abs(np.diff(rssi_arr))) / 5.0
        feats[19] = float(len(frames))

        return feats

    # ------------------------------------------------------------------
    # 3. Subcarrier correlation features
    # ------------------------------------------------------------------

    def extract_correlation_features(
        self, frames: list[CSIFrame]
    ) -> np.ndarray:
        """Eigenvalue spectrum of the subcarrier correlation matrix → ``(12,)``."""
        feats = np.zeros(self.CORRELATION_FEATURES, dtype=np.float32)

        amp_mat = _build_matrix(frames, self.num_subcarriers, "amplitudes")
        if amp_mat.shape[0] < 5:
            return feats

        step = max(1, self.num_subcarriers // 16)
        sub = amp_mat[:, ::step]
        corr = np.corrcoef(sub.T)
        corr = np.nan_to_num(corr, nan=0.0)

        eigs = np.sort(np.abs(np.linalg.eigvalsh(corr)))[::-1]
        total_e = np.sum(eigs) + 1e-8

        feats[0] = eigs[0] / total_e
        feats[1] = eigs[1] / total_e if len(eigs) > 1 else 0
        feats[2] = eigs[2] / total_e if len(eigs) > 2 else 0
        feats[3] = np.sum(eigs[:3]) / total_e
        feats[4] = float(np.sum(eigs > total_e * 0.01))

        tri = corr[np.triu_indices_from(corr, k=1)]
        feats[5] = np.mean(tri)
        feats[6] = np.std(tri)
        feats[7] = np.min(tri)
        feats[8] = float(np.sum(tri > 0.8))
        feats[9] = float(np.sum(tri < 0.2))
        feats[10] = np.mean(np.abs(np.diff(np.diag(corr, 1))))

        try:
            feats[11] = min(abs(np.linalg.det(corr)), 1.0)
        except np.linalg.LinAlgError:
            feats[11] = 0.0

        return feats

    # ------------------------------------------------------------------
    # 4. Environment fingerprint
    # ------------------------------------------------------------------

    def extract_fingerprint_features(
        self, frames: list[CSIFrame], node_id: str
    ) -> np.ndarray:
        """Deviation from stored baseline → ``(16,)``."""
        feats = np.zeros(self.FINGERPRINT_FEATURES, dtype=np.float32)

        amp_mat = _build_matrix(frames, self.num_subcarriers, "amplitudes")
        if amp_mat.shape[0] < 10:
            return feats

        cur_mean = np.mean(amp_mat, axis=0)
        cur_std = np.std(amp_mat, axis=0)

        if node_id not in self._baselines:
            self._baselines[node_id] = cur_mean.copy()
            self._baseline_counts[node_id] = amp_mat.shape[0]
            deviation = np.zeros_like(cur_mean)
        else:
            bl = self._baselines[node_id]
            ml = min(len(bl), len(cur_mean))
            deviation = cur_mean[:ml] - bl[:ml]

        feats[0] = np.mean(np.abs(deviation))
        feats[1] = np.max(np.abs(deviation)) if len(deviation) > 0 else 0
        feats[2] = np.std(deviation) if len(deviation) > 0 else 0
        feats[3] = float(
            np.sum(np.abs(deviation) > np.std(deviation) * 2)
        ) if len(deviation) > 1 else 0
        feats[4] = np.mean(cur_mean)
        feats[5] = np.std(cur_mean)
        feats[6] = np.mean(cur_std)

        feats[7] = float(np.sum(cur_mean < np.mean(cur_mean) * 0.15))

        s = np.sort(cur_mean)[::-1]
        s_norm = s / (np.sum(s) + 1e-8)
        feats[8] = float(-np.sum(s_norm * np.log(s_norm + 1e-8)))

        feats[9] = float(self._baseline_counts.get(node_id, 0))
        feats[10] = np.mean(deviation ** 2) if len(deviation) > 0 else 0

        if node_id in self._baselines and len(self._baselines[node_id]) == len(cur_mean):
            feats[11] = float(
                np.corrcoef(self._baselines[node_id], cur_mean)[0, 1]
            )
        else:
            feats[11] = 1.0

        feats[12] = np.mean(np.var(amp_mat, axis=0)) / (
            np.mean(cur_mean) ** 2 + 1e-8
        )

        phase_mat = _build_matrix(frames, self.num_subcarriers, "phases")
        if phase_mat.shape[0] > 0:
            feats[13] = np.std(np.mean(phase_mat, axis=0))
        feats[14] = np.mean(np.abs(deviation)) / (
            np.mean(self._baselines.get(node_id, cur_mean)) + 1e-6
        )
        feats[15] = float(amp_mat.shape[0])

        return feats

    # ------------------------------------------------------------------
    # Combined extraction
    # ------------------------------------------------------------------

    def extract_all(
        self, frames: list[CSIFrame], node_id: str
    ) -> np.ndarray:
        """Full feature vector from a window of frames → ``(72,)``."""
        if not frames:
            return np.zeros(self.TOTAL_FEATURES, dtype=np.float32)

        return np.concatenate(
            [
                self.extract_frame_features(frames[-1]),
                self.extract_temporal_features(frames),
                self.extract_correlation_features(frames),
                self.extract_fingerprint_features(frames, node_id),
            ]
        )

    # ------------------------------------------------------------------
    # Baseline management
    # ------------------------------------------------------------------

    def update_baseline(
        self,
        node_id: str,
        frames: list[CSIFrame],
        alpha: float = 0.01,
    ) -> None:
        """Exponential moving average baseline update."""
        amp_mat = _build_matrix(frames, self.num_subcarriers, "amplitudes")
        if amp_mat.shape[0] == 0:
            return

        cur = np.mean(amp_mat, axis=0)

        if node_id in self._baselines:
            bl = self._baselines[node_id]
            ml = min(len(bl), len(cur))
            self._baselines[node_id][:ml] = (
                (1 - alpha) * bl[:ml] + alpha * cur[:ml]
            )
        else:
            self._baselines[node_id] = cur.copy()

        self._baseline_counts[node_id] = (
            self._baseline_counts.get(node_id, 0) + amp_mat.shape[0]
        )

    def save_baselines(self, path: str) -> None:
        np.savez(
            path,
            **{f"bl_{k}": v for k, v in self._baselines.items()},
            counts=np.array(
                list(self._baseline_counts.items()), dtype=object
            ),
        )

    def load_baselines(self, path: str) -> None:
        data = np.load(path, allow_pickle=True)
        for key in data.files:
            if key.startswith("bl_"):
                self._baselines[key[3:]] = data[key]


# ======================================================================
# Module-level helpers
# ======================================================================


def _build_matrix(
    frames: list[CSIFrame], nsub: int, attr: str
) -> np.ndarray:
    """Stack frame arrays into ``(N, nsub)`` matrix, filtering bad frames."""
    rows = []
    for f in frames:
        arr = getattr(f, attr)
        if len(arr) >= nsub:
            rows.append(arr[:nsub])
    if not rows:
        return np.empty((0, nsub), dtype=np.float32)
    return np.stack(rows).astype(np.float32)


def _skewness(arr: np.ndarray) -> float:
    m, s = np.mean(arr), np.std(arr)
    return float(np.mean(((arr - m) / s) ** 3)) if s > 1e-8 else 0.0


def _kurtosis(arr: np.ndarray) -> float:
    m, s = np.mean(arr), np.std(arr)
    return float(np.mean(((arr - m) / s) ** 4) - 3.0) if s > 1e-8 else 0.0


def _phase_linearity(phases: np.ndarray) -> float:
    x = np.arange(len(phases), dtype=np.float32)
    c = np.polyfit(x, phases, 1)
    return float(np.mean((phases - np.polyval(c, x)) ** 2))


def _phase_slope(phases: np.ndarray) -> float:
    x = np.arange(len(phases), dtype=np.float32)
    return float(np.polyfit(x, phases, 1)[0])


def _temporal_autocorr(matrix: np.ndarray, lag: int) -> float:
    if matrix.shape[0] <= lag:
        return 0.0
    ts = np.mean(matrix, axis=1)
    m, v = np.mean(ts), np.var(ts)
    if v < 1e-8:
        return 0.0
    n = len(ts)
    return float(np.mean((ts[: n - lag] - m) * (ts[lag:] - m)) / v)
