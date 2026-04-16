"""IQ Recording Replay Service.

Replays archived SigMF recordings through the RF feature extraction and anomaly
detection pipeline, as if the IQ data were being captured live. Useful for:
- Re-analyzing historical captures with updated models
- Training data generation (annotate signals in replayed recordings)
- Testing the SDR pipeline without hardware
- Demonstration and evaluation
"""

import asyncio
import logging
import numpy as np
from pathlib import Path
from datetime import datetime, timezone

from services.shared.sigmf import SigMFRecording
from services.normalization.rf_features import RFFeatureExtractor, RFFeatures
from services.shared.schemas import ObservationCreate, SourceType


class IQReplayService:
    def __init__(self, archive_dir: str = "/mnt/nexus-nas/orbital-sigint/raw/hackrf"):
        self.archive_dir = Path(archive_dir)
        self.rf_extractor = RFFeatureExtractor()
        self.logger = logging.getLogger("iq_replay")

    def list_recordings(self) -> list[dict]:
        """List all available SigMF recordings."""
        recordings = []
        for meta_file in sorted(self.archive_dir.glob("**/*.sigmf-meta")):
            try:
                rec = SigMFRecording.load(str(meta_file.with_suffix("")))
                data_file = meta_file.with_suffix(".sigmf-data")
                size_mb = data_file.stat().st_size / 1e6 if data_file.exists() else 0

                recordings.append({
                    "name": meta_file.stem,
                    "path": str(meta_file.parent / meta_file.stem),
                    "size_mb": round(size_mb, 2),
                    "sample_rate": rec.global_meta.core_sample_rate,
                    "datatype": rec.global_meta.core_datatype,
                    "hw": rec.global_meta.core_hw,
                    "captures": len(rec.captures),
                    "annotations": len(rec.annotations),
                    "center_freq_hz": rec.captures[0].core_frequency if rec.captures else 0,
                    "datetime": rec.captures[0].core_datetime if rec.captures else "",
                })
            except Exception as e:
                self.logger.debug(f"Failed to read {meta_file}: {e}")

        return recordings

    async def replay(self, recording_path: str, segment_seconds: float = 1.0,
                     speed: float = 1.0) -> list[ObservationCreate]:
        """Replay a SigMF recording and generate observations.

        Args:
            recording_path: Path to SigMF recording (without extension).
            segment_seconds: Analysis window size in seconds.
            speed: Replay speed multiplier (1.0 = real-time, 0 = no delay).

        Returns:
            List of observations generated from the recording.
        """
        rec = SigMFRecording.load(recording_path)
        self.logger.info(
            f"Replaying: {recording_path} "
            f"(SR={rec.global_meta.core_sample_rate / 1e6:.1f}MHz, "
            f"HW={rec.global_meta.core_hw})"
        )

        sample_rate = rec.global_meta.core_sample_rate
        center_freq = rec.captures[0].core_frequency if rec.captures else 0
        segment_samples = int(sample_rate * segment_seconds)

        self.rf_extractor = RFFeatureExtractor(sample_rate=sample_rate)

        all_samples = rec.read_samples()
        total_segments = len(all_samples) // segment_samples

        observations = []

        for i in range(total_segments):
            start = i * segment_samples
            segment = all_samples[start:start + segment_samples]

            features = self.rf_extractor.extract(segment, center_freq=center_freq)

            # Generate observation for this segment
            obs = ObservationCreate(
                source_type=SourceType.SDR_HACKRF,
                source_name=f"replay_{Path(recording_path).stem}",
                timestamp_start=datetime.now(timezone.utc),
                signal_summary={
                    "replay": True,
                    "source_recording": Path(recording_path).name,
                    "segment_index": i,
                    "center_frequency_hz": center_freq,
                    "signals_detected": features.n_signals_detected,
                    "peak_power_dbm": features.peak_power_dbm,
                    "snr_db": features.snr_db,
                    "noise_floor_dbm": features.noise_floor_dbm,
                    "spectral_flatness": features.spectral_flatness,
                },
                confidence_raw=min(features.snr_db / 30, 0.9) if features.n_signals_detected > 0 else 0.2,
                metadata={
                    "device": rec.global_meta.core_hw,
                    "sample_rate": sample_rate,
                    "recording": Path(recording_path).name,
                },
            )
            observations.append(obs)

            if speed > 0:
                await asyncio.sleep(segment_seconds / speed)

            if (i + 1) % 10 == 0:
                self.logger.info(
                    f"  Replay progress: {i + 1}/{total_segments} segments, "
                    f"{len(observations)} observations"
                )

        self.logger.info(
            f"Replay complete: {len(observations)} observations "
            f"from {total_segments} segments"
        )
        return observations

    async def replay_with_annotations(self, recording_path: str) -> list[dict]:
        """Replay and compare detected signals against stored annotations.

        Returns a list of annotation match results showing whether the current
        feature extraction pipeline detects signals that were previously annotated.
        """
        rec = SigMFRecording.load(recording_path)
        sample_rate = rec.global_meta.core_sample_rate
        center_freq = rec.captures[0].core_frequency if rec.captures else 0

        self.rf_extractor = RFFeatureExtractor(sample_rate=sample_rate)

        all_samples = rec.read_samples()
        total_samples = len(all_samples)

        results = []
        for annotation in rec.annotations:
            ann_start = annotation.core_sample_start
            ann_count = annotation.core_sample_count
            if ann_count == 0 or ann_start + ann_count > total_samples:
                results.append({
                    "annotation_label": annotation.core_label,
                    "annotation_description": annotation.core_description,
                    "sample_start": ann_start,
                    "sample_count": ann_count,
                    "matched": False,
                    "reason": "out_of_range",
                })
                continue

            segment = all_samples[ann_start:ann_start + ann_count]
            features = self.rf_extractor.extract(segment, center_freq=center_freq)

            matched = features.n_signals_detected > 0
            results.append({
                "annotation_label": annotation.core_label,
                "annotation_description": annotation.core_description,
                "sample_start": ann_start,
                "sample_count": ann_count,
                "matched": matched,
                "signals_detected": features.n_signals_detected,
                "snr_db": features.snr_db,
                "peak_power_dbm": features.peak_power_dbm,
            })

        matched_count = sum(1 for r in results if r["matched"])
        self.logger.info(
            f"Annotation verification: {matched_count}/{len(results)} matched"
        )
        return results
