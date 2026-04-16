"""Tests for the feature extraction pipeline."""

from __future__ import annotations

import tempfile
from datetime import datetime, timezone

import numpy as np
import pytest

from services.normalization.feature_extraction import (
    GLOBAL_VECTOR_LENGTH,
    FeatureExtractor,
)
from tests.fixtures.observations import (
    make_acled_observation,
    make_adsb_observation,
    make_csi_observation,
    make_firms_observation,
    make_gdelt_observation,
)


@pytest.fixture
def extractor() -> FeatureExtractor:
    return FeatureExtractor()


# ======================================================================
# Single extraction
# ======================================================================


class TestExtractSingle:
    def test_acled(self, extractor: FeatureExtractor):
        obs = make_acled_observation()
        vec = extractor.extract_single(obs)
        assert vec.shape == (GLOBAL_VECTOR_LENGTH,)
        assert vec.dtype == np.float32
        # Temporal features should be populated (not NaN)
        assert not np.isnan(vec[0])

    def test_firms(self, extractor: FeatureExtractor):
        obs = make_firms_observation(frp=200.0)
        vec = extractor.extract_single(obs)
        assert vec.shape == (GLOBAL_VECTOR_LENGTH,)
        # Thermal features should be populated
        # Offset: temporal(7) + spatial(5) + conf(3) + conflict(8) = 23
        thermal_start = 7 + 5 + 3 + 8
        thermal_slice = vec[thermal_start : thermal_start + 6]
        assert not np.all(np.isnan(thermal_slice))
        # FRP feature should be > 0
        assert thermal_slice[0] > 0

    def test_celestrak(self, extractor: FeatureExtractor):
        from services.shared.schemas import ObservationRead, SourceType
        from uuid import uuid4

        obs = ObservationRead(
            observation_id=uuid4(),
            source_type=SourceType.ISS_EPHEMERIS,
            source_name="celestrak",
            timestamp_start=datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc),
            altitude_m=420000,
            signal_summary={
                "velocity_km_s": 7.66,
                "inclination": 51.6,
                "mean_motion": 15.5,
            },
            ingested_at=datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc),
        )
        vec = extractor.extract_single(obs)
        # Orbital features offset: temporal(7)+spatial(5)+conf(3)+conflict(8)+thermal(6)+flight(5)=34
        orbital_start = 7 + 5 + 3 + 8 + 6 + 5
        orbital_slice = vec[orbital_start : orbital_start + 6]
        assert not np.all(np.isnan(orbital_slice))


# ======================================================================
# Batch extraction
# ======================================================================


class TestExtractBatch:
    def test_shape(self, extractor: FeatureExtractor):
        obs = [
            make_acled_observation(),
            make_firms_observation(),
            make_gdelt_observation(),
            make_adsb_observation(),
            make_csi_observation(),
        ]
        mat = extractor.extract_batch(obs)
        assert mat.shape == (5, GLOBAL_VECTOR_LENGTH)
        assert mat.dtype == np.float32

    def test_empty(self, extractor: FeatureExtractor):
        mat = extractor.extract_batch([])
        assert mat.shape == (0, GLOBAL_VECTOR_LENGTH)


# ======================================================================
# Aggregate extraction
# ======================================================================


class TestExtractAggregate:
    def test_length(self, extractor: FeatureExtractor):
        obs = [make_acled_observation() for _ in range(10)]
        agg = extractor.extract_aggregate(obs)
        assert agg.shape == (20,)
        assert agg.dtype == np.float32

    def test_empty(self, extractor: FeatureExtractor):
        agg = extractor.extract_aggregate([])
        assert agg.shape == (20,)
        assert np.all(agg == 0)


# ======================================================================
# Individual feature families
# ======================================================================


class TestTemporalFeatures:
    def test_noon(self, extractor: FeatureExtractor):
        obs = make_acled_observation(
            timestamp=datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        )
        vec = extractor.extract_single(obs)
        hour_feature = vec[0]  # hour / 24
        assert hour_feature == pytest.approx(0.5, abs=0.01)


class TestSpatialFeatures:
    def test_equator(self, extractor: FeatureExtractor):
        obs = make_acled_observation(lat=0.0, lon=0.0)
        vec = extractor.extract_single(obs)
        lat_feature = vec[7]  # spatial starts at offset 7
        assert lat_feature == pytest.approx(0.0, abs=0.01)

    def test_has_location_flag(self, extractor: FeatureExtractor):
        obs_with = make_acled_observation(lat=50.0, lon=30.0)
        obs_without = make_csi_observation()  # no lat/lon
        v1 = extractor.extract_single(obs_with)
        v2 = extractor.extract_single(obs_without)
        assert v1[11] == 1.0  # spatial[4] = has_location
        assert v2[11] == 0.0


# ======================================================================
# Normalisation
# ======================================================================


class TestNormalisation:
    def test_roundtrip(self, extractor: FeatureExtractor):
        obs = [make_acled_observation() for _ in range(50)]
        obs += [make_firms_observation() for _ in range(50)]
        features = extractor.extract_batch(obs)

        extractor.fit_normalization(features)
        normalised = extractor.normalize(features)

        # Mean should be near 0, std near 1 (for non-NaN columns)
        col_means = np.nanmean(normalised, axis=0)
        non_nan_cols = ~np.all(np.isnan(features), axis=0)
        assert np.allclose(col_means[non_nan_cols], 0.0, atol=0.5)

    def test_raises_without_fit(self, extractor: FeatureExtractor):
        features = np.random.randn(10, GLOBAL_VECTOR_LENGTH).astype(np.float32)
        with pytest.raises(RuntimeError, match="fit_normalization"):
            extractor.normalize(features)

    def test_save_load(self, extractor: FeatureExtractor, tmp_path):
        obs = [make_acled_observation() for _ in range(30)]
        features = extractor.extract_batch(obs)
        extractor.fit_normalization(features)

        path = str(tmp_path / "norm.npz")
        extractor.save_normalization(path)

        ext2 = FeatureExtractor()
        ext2.load_normalization(path)

        assert np.allclose(extractor._means, ext2._means)
        assert np.allclose(extractor._stds, ext2._stds)


class TestNaNHandling:
    def test_no_nan_after_normalize(self, extractor: FeatureExtractor):
        obs = [make_csi_observation() for _ in range(20)]
        features = extractor.extract_batch(obs)
        extractor.fit_normalization(features)
        normalised = extractor.normalize(features)
        assert not np.any(np.isnan(normalised))


# ======================================================================
# Feature names
# ======================================================================


class TestFeatureNames:
    def test_count_matches_vector(self, extractor: FeatureExtractor):
        names = extractor.get_feature_names()
        assert len(names) == GLOBAL_VECTOR_LENGTH
