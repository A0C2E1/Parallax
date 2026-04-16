"""HackRF One broadband SDR source module.

Captures IQ data from HackRF One (1 MHz - 6 GHz), extracts RF features,
archives recordings in SigMF format, and produces Observations.

The HackRF One provides:
- 1 MHz to 6 GHz frequency range
- Up to 20 MHz bandwidth
- 8-bit quadrature samples (CU8) or via SoapySDR as CF32

Integration approach:
1. GNU Radio flowgraph captures IQ at target frequency/bandwidth
2. Samples streamed to Python via ZMQ or file sink
3. RF feature extraction runs on each capture segment
4. Significant detections become Observations
5. Full IQ archived in SigMF format on NFS

This module is READY for when HackRF hardware is acquired.
Currently runs with synthetic data for pipeline testing.
"""

import asyncio
import logging
import os
import numpy as np
from datetime import datetime, timezone, timedelta
from pathlib import Path

from services.sources.base import BaseSource
from services.shared.schemas import ObservationCreate, SourceType
from services.shared.sigmf import SigMFRecording
from services.normalization.rf_features import RFFeatureExtractor, RFFeatures


class HackRFSource(BaseSource):
    source_type = SourceType.SDR_HACKRF
    source_name = "hackrf_one"

    # Default scan plan: frequencies to monitor
    DEFAULT_SCAN_PLAN = [
        {"center_freq": 433.92e6, "bandwidth": 2e6, "label": "ISM 433MHz", "dwell_seconds": 5},
        {"center_freq": 868e6, "bandwidth": 2e6, "label": "ISM 868MHz", "dwell_seconds": 5},
        {"center_freq": 915e6, "bandwidth": 2e6, "label": "ISM 915MHz", "dwell_seconds": 5},
        {"center_freq": 1090e6, "bandwidth": 2e6, "label": "ADS-B 1090MHz", "dwell_seconds": 5},
        {"center_freq": 1575.42e6, "bandwidth": 2e6, "label": "GPS L1", "dwell_seconds": 5},
        {"center_freq": 2437e6, "bandwidth": 20e6, "label": "WiFi 2.4GHz Ch6", "dwell_seconds": 3},
    ]

    def __init__(self, config: dict | None = None):
        super().__init__(config)
        self.scan_plan = self.config.get("scan_plan", self.DEFAULT_SCAN_PLAN)
        self.archive_dir = Path(self.config.get("archive_dir", "/mnt/nexus-nas/orbital-sigint/raw/hackrf"))
        self.sample_rate = float(self.config.get("sample_rate", 2e6))
        self.rf_extractor = RFFeatureExtractor(sample_rate=self.sample_rate)
        self.hardware_available = False
        self._check_hardware()

    def _check_hardware(self):
        """Check if HackRF hardware is available."""
        try:
            import subprocess
            result = subprocess.run(["hackrf_info"], capture_output=True, timeout=5)
            self.hardware_available = result.returncode == 0
            if self.hardware_available:
                self.logger.info("HackRF One detected")
            else:
                self.logger.info("HackRF One not detected — using synthetic mode")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            self.logger.info("hackrf_info not found — HackRF not available")
            self.hardware_available = False

    async def fetch(self) -> list[ObservationCreate]:
        """Execute scan plan and return observations for detected signals."""
        observations = []

        for scan in self.scan_plan:
            try:
                if self.hardware_available:
                    iq_samples = await self._capture_real(scan)
                else:
                    iq_samples = self._generate_synthetic(scan)

                if iq_samples is None or len(iq_samples) == 0:
                    continue

                # Extract features
                features = self.rf_extractor.extract(iq_samples, center_freq=scan["center_freq"])

                # Archive if significant signals detected
                if features.n_signals_detected > 0 or features.snr_db > 15:
                    self._archive_capture(iq_samples, scan, features)

                # Create observations for detected signals
                if features.n_signals_detected > 0:
                    obs = self._features_to_observation(features, scan)
                    observations.append(obs)

                # Always create a baseline observation for the scan
                observations.append(self._baseline_observation(features, scan))

            except Exception as e:
                self.logger.error(f"Scan error at {scan['label']}: {e}")

        self.logger.info(f"HackRF: {len(observations)} observations from {len(self.scan_plan)} scan points")
        return observations

    async def _capture_real(self, scan: dict) -> np.ndarray | None:
        """Capture IQ samples from real HackRF hardware.

        Uses hackrf_transfer CLI or SoapySDR Python bindings.
        """
        try:
            import tempfile

            n_samples = int(self.sample_rate * scan["dwell_seconds"])
            freq = int(scan["center_freq"])

            with tempfile.NamedTemporaryFile(suffix=".raw", delete=False) as tmp:
                tmp_path = tmp.name

            # hackrf_transfer captures raw 8-bit IQ
            cmd = [
                "hackrf_transfer",
                "-r", tmp_path,
                "-f", str(freq),
                "-s", str(int(self.sample_rate)),
                "-n", str(n_samples * 2),  # *2 for I+Q bytes
            ]

            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=scan["dwell_seconds"] + 10)

            if proc.returncode != 0:
                self.logger.warning(f"hackrf_transfer error: {stderr.decode()[:200]}")
                return None

            # Read raw CU8 (unsigned 8-bit I, Q pairs)
            raw = np.fromfile(tmp_path, dtype=np.uint8)
            os.unlink(tmp_path)

            # Convert CU8 to complex float
            iq = (raw[0::2].astype(np.float32) - 128) / 128 + \
                 1j * (raw[1::2].astype(np.float32) - 128) / 128

            return iq

        except Exception as e:
            self.logger.error(f"Real capture failed: {e}")
            return None

    def _generate_synthetic(self, scan: dict) -> np.ndarray:
        """Generate synthetic IQ data for pipeline testing."""
        n_samples = int(self.sample_rate * scan["dwell_seconds"])
        t = np.arange(n_samples) / self.sample_rate

        # Noise floor
        noise = (np.random.randn(n_samples) + 1j * np.random.randn(n_samples)) * 0.01

        # Add a synthetic signal at center frequency + small offset
        if np.random.random() > 0.5:  # 50% chance of signal present
            freq_offset = np.random.uniform(-self.sample_rate / 4, self.sample_rate / 4)
            signal_power = np.random.uniform(0.05, 0.5)
            signal = signal_power * np.exp(2j * np.pi * freq_offset * t)
            # Add simple modulation
            mod_freq = np.random.uniform(100, 5000)
            signal *= np.cos(2 * np.pi * mod_freq * t)
            return noise + signal

        return noise

    def _archive_capture(self, iq_samples: np.ndarray, scan: dict, features: RFFeatures):
        """Archive IQ capture in SigMF format."""
        try:
            timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            freq_mhz = scan["center_freq"] / 1e6
            name = f"hackrf_{freq_mhz:.0f}MHz_{timestamp}"

            rec = SigMFRecording(str(self.archive_dir / name))
            rec.configure(
                sample_rate=self.sample_rate,
                center_freq=scan["center_freq"],
                hw="HackRF One",
                node_id="hackrf-01",
                purpose="scan_plan",
            )
            rec.start_recording()
            rec.write_samples(iq_samples)

            # Annotate detected signals
            for i in range(features.n_signals_detected):
                rec.add_annotation(
                    sample_start=0, sample_count=len(iq_samples),
                    label=f"signal_{i}",
                    description=f"Detected signal in {scan['label']}",
                    confidence=min(features.snr_db / 30, 1.0),
                )

            rec.stop_recording()
        except Exception as e:
            self.logger.debug(f"Archive failed: {e}")

    def _features_to_observation(self, features: RFFeatures, scan: dict) -> ObservationCreate:
        """Create observation from detected signals."""
        return self._make_observation(
            timestamp_start=datetime.now(timezone.utc),
            signal_summary={
                "scan_label": scan["label"],
                "center_frequency_hz": scan["center_freq"],
                "bandwidth_hz": scan.get("bandwidth", self.sample_rate),
                "signals_detected": features.n_signals_detected,
                "peak_power_dbm": features.peak_power_dbm,
                "peak_frequency_hz": features.peak_frequency_hz,
                "snr_db": features.snr_db,
                "occupied_bandwidth_hz": features.occupied_bandwidth_hz,
                "spectral_flatness": features.spectral_flatness,
                "noise_floor_dbm": features.noise_floor_dbm,
            },
            confidence_raw=min(features.snr_db / 30, 0.95),
            metadata={
                "device": "hackrf_one",
                "sample_rate": self.sample_rate,
                "dwell_seconds": scan["dwell_seconds"],
                "hardware_available": self.hardware_available,
            },
        )

    def _baseline_observation(self, features: RFFeatures, scan: dict) -> ObservationCreate:
        """Create baseline spectrum observation (always, even without signals)."""
        return self._make_observation(
            timestamp_start=datetime.now(timezone.utc),
            signal_summary={
                "scan_label": scan["label"],
                "center_frequency_hz": scan["center_freq"],
                "observation_type": "spectrum_baseline",
                "noise_floor_dbm": features.noise_floor_dbm,
                "spectral_flatness": features.spectral_flatness,
                "total_power_dbm": features.total_power_dbm,
            },
            confidence_raw=0.3,  # Baseline observations are low confidence
            metadata={"device": "hackrf_one", "type": "baseline"},
        )

    async def health_check(self) -> bool:
        return True  # Always available (falls back to synthetic)
