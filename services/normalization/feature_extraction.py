"""Feature extraction pipeline — converts raw Observations into numeric vectors.

Each source type has a different raw structure, but the output is a uniform
numpy array of shape ``(GLOBAL_VECTOR_LENGTH,)`` with NaN for inapplicable
features.

Feature families (blueprint Section 6.2):

* **temporal**: hour, day-of-week, minutes-since-midnight, is_weekend, …
* **spatial**: normalised lat/lon, altitude, absolute-latitude, has-location
* **source_confidence**: raw, squared, high-confidence flag
* **conflict**: fatalities, event-type one-hot, geo-precision
* **thermal**: FRP, brightness, confidence tier, night flag
* **flight**: altitude, velocity, heading, vertical-rate
* **orbital**: altitude, velocity, inclination, eccentricity
* **rf**: signal-strength, frequency, bandwidth, modulation
* **csi**: amplitude mean/variance, RSSI, noise-floor, Doppler
* **generic**: field counts, has-duration flag
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import numpy as np

from services.shared.schemas import ObservationRead

logger = logging.getLogger("feature_extraction")


# ======================================================================
# Feature-family lengths (canonical, fixed)
# ======================================================================

FEATURE_LENGTHS: dict[str, int] = {
    "temporal": 7,
    "spatial": 5,
    "source_confidence": 3,
    "conflict": 8,
    "thermal": 6,
    "flight": 5,
    "orbital": 6,
    "rf": 6,
    "csi": 8,
    "generic": 4,
}

GLOBAL_VECTOR_LENGTH: int = sum(FEATURE_LENGTHS.values())

# Reference epoch for normalised time features
_EPOCH = datetime(2020, 1, 1, tzinfo=timezone.utc)


# ======================================================================
# Extractor
# ======================================================================


class FeatureExtractor:
    """Extracts fixed-length numeric feature vectors from observations.

    Two extraction modes:

    1. **Per-observation** (``extract_single`` / ``extract_batch``):
       returns ``(GLOBAL_VECTOR_LENGTH,)`` or ``(N, GLOBAL_VECTOR_LENGTH)``.
    2. **Aggregate** (``extract_aggregate``): summarises a group of
       observations into a single 20-element vector for sweep-level scoring.

    Optional z-score normalisation via ``fit_normalization`` /
    ``normalize`` / ``save_normalization`` / ``load_normalization``.
    """

    def __init__(self) -> None:
        self._means: np.ndarray | None = None
        self._stds: np.ndarray | None = None
        self._fitted: bool = False

    # ------------------------------------------------------------------
    # Public API — single / batch / aggregate
    # ------------------------------------------------------------------

    def extract_single(self, obs: ObservationRead) -> np.ndarray:
        """Extract feature vector from one observation.

        Returns ``np.float32`` array of shape ``(GLOBAL_VECTOR_LENGTH,)``.
        Inapplicable features are ``NaN``.
        """
        vec = np.full(GLOBAL_VECTOR_LENGTH, np.nan, dtype=np.float32)
        off = 0

        def _put(arr: np.ndarray, length: int) -> None:
            nonlocal off
            vec[off : off + length] = arr
            off += length

        _put(_temporal(obs), FEATURE_LENGTHS["temporal"])
        _put(_spatial(obs), FEATURE_LENGTHS["spatial"])
        _put(_confidence(obs), FEATURE_LENGTHS["source_confidence"])

        source = obs.source_type if isinstance(obs.source_type, str) else obs.source_type.value

        _put(
            _conflict(obs)
            if source in ("api_acled", "api_gdelt", "historical_conflict")
            else np.full(FEATURE_LENGTHS["conflict"], np.nan, dtype=np.float32),
            FEATURE_LENGTHS["conflict"],
        )
        _put(
            _thermal(obs) if source == "api_firms"
            else np.full(FEATURE_LENGTHS["thermal"], np.nan, dtype=np.float32),
            FEATURE_LENGTHS["thermal"],
        )
        _put(
            _flight(obs) if source == "api_adsb"
            else np.full(FEATURE_LENGTHS["flight"], np.nan, dtype=np.float32),
            FEATURE_LENGTHS["flight"],
        )
        _put(
            _orbital(obs) if source == "iss_ephemeris"
            else np.full(FEATURE_LENGTHS["orbital"], np.nan, dtype=np.float32),
            FEATURE_LENGTHS["orbital"],
        )
        _put(
            _rf(obs)
            if source in ("rf_flipper", "sdr_hackrf", "sdr_kraken")
            else np.full(FEATURE_LENGTHS["rf"], np.nan, dtype=np.float32),
            FEATURE_LENGTHS["rf"],
        )
        _put(
            _csi(obs) if source == "wifi_csi"
            else np.full(FEATURE_LENGTHS["csi"], np.nan, dtype=np.float32),
            FEATURE_LENGTHS["csi"],
        )
        _put(_generic(obs), FEATURE_LENGTHS["generic"])

        return vec

    def extract_batch(self, observations: list[ObservationRead]) -> np.ndarray:
        """Extract features for *N* observations → ``(N, GLOBAL_VECTOR_LENGTH)``."""
        if not observations:
            return np.empty((0, GLOBAL_VECTOR_LENGTH), dtype=np.float32)
        return np.stack([self.extract_single(o) for o in observations])

    def extract_aggregate(self, observations: list[ObservationRead]) -> np.ndarray:
        """Summarise a group of observations into a single 20-element vector.

        Used for sweep-level anomaly detection.
        """
        if not observations:
            return np.zeros(20, dtype=np.float32)

        source_counts: dict[str, int] = {}
        for o in observations:
            s = o.source_type if isinstance(o.source_type, str) else o.source_type.value
            source_counts[s] = source_counts.get(s, 0) + 1

        confs = [o.confidence_raw for o in observations if o.confidence_raw is not None]
        lats = [o.lat for o in observations if o.lat is not None]
        lons = [o.lon for o in observations if o.lon is not None]
        times = [
            (o.timestamp_start - _EPOCH).total_seconds()
            for o in observations
            if o.timestamp_start
        ]

        feats: list[float] = [
            float(len(observations)),
            float(len(source_counts)),
            float(np.mean(confs)) if confs else 0.0,
            float(np.std(confs)) if len(confs) > 1 else 0.0,
            float(np.median(confs)) if confs else 0.0,
            float(np.std(lats)) if len(lats) > 1 else 0.0,
            float(np.std(lons)) if len(lons) > 1 else 0.0,
            float(np.mean(lats)) if lats else 0.0,
            float(np.mean(lons)) if lons else 0.0,
            float(np.std(times)) if len(times) > 1 else 0.0,
            float(max(times) - min(times)) if len(times) > 1 else 0.0,
        ]

        for key in (
            "api_acled", "api_gdelt", "api_firms", "iss_ephemeris",
            "api_adsb", "api_ais", "rf_flipper", "wifi_csi", "api_radiation",
        ):
            feats.append(float(source_counts.get(key, 0)))

        return np.array(feats[:20], dtype=np.float32)

    # ------------------------------------------------------------------
    # Normalisation
    # ------------------------------------------------------------------

    def fit_normalization(self, vectors: np.ndarray) -> None:
        """Compute z-score parameters from training data."""
        self._means = np.nanmean(vectors, axis=0)
        self._stds = np.nanstd(vectors, axis=0)
        self._stds[self._stds < 1e-8] = 1.0
        self._means = np.nan_to_num(self._means, nan=0.0)
        self._fitted = True
        logger.info(
            "Normalisation fitted on %d samples, %d features",
            vectors.shape[0],
            vectors.shape[1],
        )

    def normalize(self, vectors: np.ndarray) -> np.ndarray:
        """Apply z-score normalisation.  NaN → 0 (mean)."""
        if not self._fitted:
            raise RuntimeError("Call fit_normalization() first")
        return (
            (np.nan_to_num(vectors, nan=0.0) - self._means) / self._stds
        ).astype(np.float32)

    def save_normalization(self, path: str) -> None:
        np.savez(path, means=self._means, stds=self._stds)

    def load_normalization(self, path: str) -> None:
        data = np.load(path)
        self._means = data["means"]
        self._stds = data["stds"]
        self._fitted = True

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    def get_feature_names(self) -> list[str]:
        """Ordered list of feature names matching vector positions."""
        names: list[str] = []
        for family, length in FEATURE_LENGTHS.items():
            for i in range(length):
                names.append(f"{family}_{i}")
        return names


# ======================================================================
# Per-family extractors (module-level pure functions)
# ======================================================================


def _temporal(obs: ObservationRead) -> np.ndarray:
    t = obs.timestamp_start
    if not t:
        return np.zeros(7, dtype=np.float32)
    return np.array(
        [
            t.hour / 24.0,
            t.weekday() / 6.0,
            (t.hour * 60 + t.minute) / 1440.0,
            1.0 if t.weekday() >= 5 else 0.0,
            t.month / 12.0,
            t.timetuple().tm_yday / 366.0,
            (t - _EPOCH).total_seconds() / 1e8,
        ],
        dtype=np.float32,
    )


def _spatial(obs: ObservationRead) -> np.ndarray:
    return np.array(
        [
            obs.lat / 90.0 if obs.lat is not None else 0.0,
            obs.lon / 180.0 if obs.lon is not None else 0.0,
            (obs.altitude_m or 0) / 500_000.0,
            abs(obs.lat or 0) / 90.0,
            1.0 if obs.lat is not None else 0.0,
        ],
        dtype=np.float32,
    )


def _confidence(obs: ObservationRead) -> np.ndarray:
    c = obs.confidence_raw or 0.0
    return np.array([c, c ** 2, 1.0 if c > 0.7 else 0.0], dtype=np.float32)


def _conflict(obs: ObservationRead) -> np.ndarray:
    ss = obs.signal_summary or {}
    fat = float(ss.get("fatalities", 0))
    et = str(ss.get("event_type", "")).lower()
    return np.array(
        [
            min(fat / 100.0, 1.0),
            np.log1p(fat) / 5.0,
            float(ss.get("geo_precision", 3)) / 3.0,
            1.0 if "battle" in et else 0.0,
            1.0 if "explosion" in et or "remote" in et else 0.0,
            1.0 if "violence" in et else 0.0,
            1.0 if "protest" in et else 0.0,
            1.0 if fat > 0 else 0.0,
        ],
        dtype=np.float32,
    )


def _thermal(obs: ObservationRead) -> np.ndarray:
    ss = obs.signal_summary or {}
    frp = float(ss.get("fire_radiative_power_MW", 0) or 0)
    bright = float(ss.get("brightness_ti4_K", 0) or 0)
    conf = {"high": 1.0, "nominal": 0.5, "low": 0.0}.get(
        ss.get("confidence", "low"), 0.25
    )
    return np.array(
        [
            min(frp / 1000.0, 1.0),
            np.log1p(frp) / 8.0,
            (bright - 300) / 200.0 if bright > 0 else 0.0,
            conf,
            1.0 if ss.get("daynight") == "N" else 0.0,
            float(ss.get("fire_type", 0)) / 3.0,
        ],
        dtype=np.float32,
    )


def _flight(obs: ObservationRead) -> np.ndarray:
    ss = obs.signal_summary or {}
    return np.array(
        [
            (obs.altitude_m or 0) / 15_000.0,
            float(ss.get("velocity", 0)) / 1000.0,
            float(ss.get("heading", 0)) / 360.0,
            float(ss.get("vertical_rate", 0)) / 5000.0,
            1.0 if ss.get("on_ground", False) else 0.0,
        ],
        dtype=np.float32,
    )


def _orbital(obs: ObservationRead) -> np.ndarray:
    ss = obs.signal_summary or {}
    return np.array(
        [
            (obs.altitude_m or 420_000) / 500_000.0,
            float(ss.get("velocity_km_s", 7.66)) / 10.0,
            float(ss.get("inclination", 51.6)) / 90.0,
            float(ss.get("mean_motion", 15.5)) / 20.0,
            float(ss.get("eccentricity", 0.0)) * 100.0,
            1.0 if ss.get("position_type") == "propagated" else 0.0,
        ],
        dtype=np.float32,
    )


def _rf(obs: ObservationRead) -> np.ndarray:
    ss = obs.signal_summary or {}
    return np.array(
        [
            float(ss.get("signal_strength_dbm", -100)) / -100.0,
            float(ss.get("frequency_hz", 0)) / 6e9,
            float(ss.get("bandwidth_hz", 0)) / 1e6,
            1.0 if ss.get("modulation") else 0.0,
            float(ss.get("snr_db", 0)) / 40.0,
            float(ss.get("duration_ms", 0)) / 10_000.0,
        ],
        dtype=np.float32,
    )


def _csi(obs: ObservationRead) -> np.ndarray:
    ss = obs.signal_summary or {}
    return np.array(
        [
            float(ss.get("mean_amplitude", 0)) / 100.0,
            float(ss.get("amplitude_variance", 0)) / 50.0,
            float(ss.get("phase_drift_rate", 0)) / 10.0,
            float(ss.get("rssi", -70)) / -100.0,
            float(ss.get("noise_floor", -90)) / -100.0,
            float(ss.get("num_subcarriers", 56)) / 64.0,
            float(ss.get("doppler_estimate", 0)) / 100.0,
            float(ss.get("correlation_score", 0)),
        ],
        dtype=np.float32,
    )


def _generic(obs: ObservationRead) -> np.ndarray:
    ss = obs.signal_summary or {}
    meta = obs.metadata or {}
    return np.array(
        [
            float(len(ss)),
            float(len(str(ss))),
            float(len(meta)),
            1.0 if obs.timestamp_end else 0.0,
        ],
        dtype=np.float32,
    )
