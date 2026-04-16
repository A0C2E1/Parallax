"""SigMF (Signal Metadata Format) implementation for Orbital SIGINT Systems.

SigMF provides a standardized way to describe recorded RF signal data (IQ samples).
Each recording consists of:
- .sigmf-data: raw IQ samples (binary)
- .sigmf-meta: JSON metadata describing the recording

Adopted from Ground Station reference (github.com/sgoudelis/ground-station).

Spec: https://github.com/gnuradio/SigMF/blob/main/sigmf-spec.md

Key metadata fields:
- global: sample_rate, datatype, description, author, hw, recorder
- captures: sample_start, frequency, datetime
- annotations: sample_start, sample_count, label, description
"""

import json
import logging
import os
import struct
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Any

import numpy as np


@dataclass
class SigMFGlobal:
    """SigMF global metadata."""
    core_datatype: str = "cf32_le"  # Complex float32 little-endian (most common for SDR)
    core_sample_rate: float = 2e6  # Hz
    core_version: str = "1.0.0"
    core_description: str = ""
    core_author: str = "Orbital SIGINT Systems"
    core_hw: str = ""  # e.g. "HackRF One" or "KrakenSDR ch0"
    core_recorder: str = "orbital-sigint"
    core_license: str = ""
    core_num_channels: int = 1
    # Extensions
    orbital_node_id: str = ""
    orbital_capture_purpose: str = ""  # "monitoring", "scheduled_pass", "anomaly_followup"


@dataclass
class SigMFCapture:
    """SigMF capture segment metadata."""
    core_sample_start: int = 0
    core_frequency: float = 0.0  # Center frequency in Hz
    core_datetime: str = ""  # ISO 8601

    def __post_init__(self):
        if not self.core_datetime:
            self.core_datetime = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass
class SigMFAnnotation:
    """SigMF annotation (labels within a recording)."""
    core_sample_start: int = 0
    core_sample_count: int = 0
    core_label: str = ""
    core_description: str = ""
    core_freq_lower_edge: float | None = None
    core_freq_upper_edge: float | None = None
    # Custom
    orbital_confidence: float | None = None
    orbital_protocol: str | None = None


class SigMFRecording:
    """Manages a SigMF recording (data + metadata pair)."""

    def __init__(self, base_path: str):
        """
        Args:
            base_path: Path without extension. Will create .sigmf-data and .sigmf-meta.
        """
        self.base_path = Path(base_path)
        self.data_path = self.base_path.with_suffix(".sigmf-data")
        self.meta_path = self.base_path.with_suffix(".sigmf-meta")
        self.logger = logging.getLogger("sigmf")

        self.global_meta = SigMFGlobal()
        self.captures: list[SigMFCapture] = []
        self.annotations: list[SigMFAnnotation] = []
        self._data_file = None
        self._sample_count = 0

    def configure(self, sample_rate: float, center_freq: float, datatype: str = "cf32_le",
                  hw: str = "", node_id: str = "", purpose: str = "monitoring"):
        """Configure recording parameters before starting capture."""
        self.global_meta.core_sample_rate = sample_rate
        self.global_meta.core_datatype = datatype
        self.global_meta.core_hw = hw
        self.global_meta.orbital_node_id = node_id
        self.global_meta.orbital_capture_purpose = purpose

        self.captures = [SigMFCapture(
            core_sample_start=0,
            core_frequency=center_freq,
        )]

    def start_recording(self):
        """Open data file for writing."""
        self.base_path.parent.mkdir(parents=True, exist_ok=True)
        self._data_file = open(self.data_path, "wb")
        self._sample_count = 0
        self.logger.info(f"Recording started: {self.data_path}")

    def write_samples(self, samples: np.ndarray):
        """Write IQ samples to the data file.

        Args:
            samples: Complex numpy array. Will be converted to match datatype.
        """
        if self._data_file is None:
            raise RuntimeError("Call start_recording() first")

        if self.global_meta.core_datatype == "cf32_le":
            # Interleave real/imag as float32 little-endian
            interleaved = np.empty(len(samples) * 2, dtype=np.float32)
            interleaved[0::2] = samples.real.astype(np.float32)
            interleaved[1::2] = samples.imag.astype(np.float32)
            self._data_file.write(interleaved.tobytes())
        elif self.global_meta.core_datatype == "ci16_le":
            # Interleave as int16 little-endian
            scale = 32767.0
            interleaved = np.empty(len(samples) * 2, dtype=np.int16)
            interleaved[0::2] = (samples.real * scale).astype(np.int16)
            interleaved[1::2] = (samples.imag * scale).astype(np.int16)
            self._data_file.write(interleaved.tobytes())
        else:
            raise ValueError(f"Unsupported datatype: {self.global_meta.core_datatype}")

        self._sample_count += len(samples)

    def add_annotation(self, sample_start: int, sample_count: int, label: str,
                       description: str = "", freq_lower: float | None = None,
                       freq_upper: float | None = None, confidence: float | None = None,
                       protocol: str | None = None):
        """Add an annotation to the recording (e.g., detected signal)."""
        self.annotations.append(SigMFAnnotation(
            core_sample_start=sample_start,
            core_sample_count=sample_count,
            core_label=label,
            core_description=description,
            core_freq_lower_edge=freq_lower,
            core_freq_upper_edge=freq_upper,
            orbital_confidence=confidence,
            orbital_protocol=protocol,
        ))

    def stop_recording(self):
        """Close data file and write metadata."""
        if self._data_file:
            self._data_file.close()
            self._data_file = None

        # Build metadata JSON
        meta = {
            "global": self._global_to_dict(),
            "captures": [self._capture_to_dict(c) for c in self.captures],
            "annotations": [self._annotation_to_dict(a) for a in self.annotations],
        }

        with open(self.meta_path, "w") as f:
            json.dump(meta, f, indent=2)

        data_size_mb = self.data_path.stat().st_size / 1e6 if self.data_path.exists() else 0
        self.logger.info(
            f"Recording stopped: {self._sample_count} samples, "
            f"{data_size_mb:.1f} MB, {len(self.annotations)} annotations"
        )

    @classmethod
    def load(cls, base_path: str) -> "SigMFRecording":
        """Load an existing SigMF recording."""
        rec = cls(base_path)
        with open(rec.meta_path) as f:
            meta = json.load(f)

        g = meta.get("global", {})
        rec.global_meta = SigMFGlobal(
            core_datatype=g.get("core:datatype", "cf32_le"),
            core_sample_rate=g.get("core:sample_rate", 2e6),
            core_version=g.get("core:version", "1.0.0"),
            core_description=g.get("core:description", ""),
            core_hw=g.get("core:hw", ""),
            core_author=g.get("core:author", ""),
        )

        rec.captures = [
            SigMFCapture(
                core_sample_start=c.get("core:sample_start", 0),
                core_frequency=c.get("core:frequency", 0),
                core_datetime=c.get("core:datetime", ""),
            ) for c in meta.get("captures", [])
        ]

        rec.annotations = [
            SigMFAnnotation(
                core_sample_start=a.get("core:sample_start", 0),
                core_sample_count=a.get("core:sample_count", 0),
                core_label=a.get("core:label", ""),
                core_description=a.get("core:description", ""),
            ) for a in meta.get("annotations", [])
        ]

        return rec

    def read_samples(self, start: int = 0, count: int | None = None) -> np.ndarray:
        """Read IQ samples from the data file."""
        if self.global_meta.core_datatype == "cf32_le":
            dtype = np.float32
            bytes_per_sample = 8  # 2 x float32
        elif self.global_meta.core_datatype == "ci16_le":
            dtype = np.int16
            bytes_per_sample = 4  # 2 x int16
        else:
            raise ValueError(f"Unsupported datatype: {self.global_meta.core_datatype}")

        with open(self.data_path, "rb") as f:
            f.seek(start * bytes_per_sample)
            if count:
                raw = np.frombuffer(f.read(count * bytes_per_sample), dtype=dtype)
            else:
                raw = np.frombuffer(f.read(), dtype=dtype)

        # Convert interleaved to complex
        if dtype == np.float32:
            return raw[0::2] + 1j * raw[1::2]
        else:
            return (raw[0::2].astype(np.float32) + 1j * raw[1::2].astype(np.float32)) / 32767.0

    def _global_to_dict(self) -> dict:
        d = {}
        for key, val in asdict(self.global_meta).items():
            if val:
                sigmf_key = key.replace("_", ":", 1) if key.startswith("core_") else f"orbital:{key.replace('orbital_', '')}"
                d[sigmf_key] = val
        return d

    def _capture_to_dict(self, c: SigMFCapture) -> dict:
        d = {}
        for key, val in asdict(c).items():
            if val is not None and val != "":
                d[key.replace("_", ":", 1)] = val
        return d

    def _annotation_to_dict(self, a: SigMFAnnotation) -> dict:
        d = {}
        for key, val in asdict(a).items():
            if val is not None and val != "" and val != 0:
                if key.startswith("core_"):
                    d[key.replace("_", ":", 1)] = val
                elif key.startswith("orbital_"):
                    d[f"orbital:{key.replace('orbital_', '')}"] = val
        return d
