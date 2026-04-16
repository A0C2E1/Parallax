"""SDR orchestrator endpoints — spectrum, bearings, recordings, manual capture."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

router = APIRouter(prefix="/api/v1/sdr", tags=["sdr"])


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------

class SDRStatus(BaseModel):
    devices: dict[str, str]  # device_id -> status
    queue_length: int
    active_tasks: dict[str, dict]  # device_id -> task summary
    completed_count: int
    scan_plan: list[dict] | None = None


class SpectrumData(BaseModel):
    psd_db: list[float]
    freq_hz: list[float]
    center_freq: float
    sample_rate: float
    timestamp: str
    noise_floor_dbm: float | None = None
    peak_power_dbm: float | None = None


class RecordingInfo(BaseModel):
    filename: str
    size_mb: float
    duration_s: float
    center_freq: float
    signals_detected: int
    timestamp: str


class BearingInfo(BaseModel):
    station_lat: float
    station_lon: float
    bearing_deg: float
    frequency_hz: float
    confidence: float
    power_dbm: float
    algorithm: str = "MUSIC"


class TriangulationInfo(BaseModel):
    lat: float
    lon: float
    error_km: float
    frequency_hz: float
    avg_confidence: float
    n_bearings: int


class BearingResponse(BaseModel):
    bearings: list[BearingInfo]
    triangulations: list[TriangulationInfo]


class CaptureRequest(BaseModel):
    center_freq_hz: float
    bandwidth_hz: float = 2e6
    duration_seconds: float = 10.0
    device: str = "hackrf"


class CaptureResponse(BaseModel):
    task_id: str
    scheduled: bool
    message: str


# ---------------------------------------------------------------------------
# Module-level state (replaced by DI when orchestrator is wired up)
# ---------------------------------------------------------------------------

_latest_spectrum: dict | None = None
_latest_bearings: list[dict] = []
_latest_triangulations: list[dict] = []


def _get_orchestrator():
    """Try to import the SDR orchestrator singleton.

    Returns None if not initialized yet — endpoints degrade gracefully.
    """
    try:
        from services.sources.sdr_orchestrator import SDROrchestrator

        # In production this would be stored on app.state during lifespan.
        # For now return a minimal stub status.
        return None
    except ImportError:
        return None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/status", response_model=SDRStatus,
            summary="SDR orchestrator status",
            description="Device inventory, task queue depth, active captures, and scan plan. "
                        "Returns stub data when no SDR hardware is connected.")
async def sdr_status():
    orch = _get_orchestrator()
    if orch:
        raw = orch.get_status()
        return SDRStatus(**raw)

    # Graceful stub when orchestrator isn't running
    return SDRStatus(
        devices={"hackrf": "offline", "krakensdr": "offline"},
        queue_length=0,
        active_tasks={},
        completed_count=0,
        scan_plan=[
            {"label": "ISM 433", "center_freq": 433.92e6, "dwell_pct": 0.2, "active": False},
            {"label": "ISM 868", "center_freq": 868e6, "dwell_pct": 0.2, "active": False},
            {"label": "ISM 915", "center_freq": 915e6, "dwell_pct": 0.2, "active": False},
            {"label": "ADS-B", "center_freq": 1090e6, "dwell_pct": 0.15, "active": False},
            {"label": "GPS L1", "center_freq": 1575.42e6, "dwell_pct": 0.15, "active": False},
            {"label": "WiFi", "center_freq": 2437e6, "dwell_pct": 0.1, "active": False},
        ],
    )


@router.get("/spectrum", response_model=SpectrumData,
            summary="Latest spectrum data",
            description="Most recent PSD (power spectral density) array and frequency axis from active SDR capture. "
                        "Returns synthetic stub data when no hardware is connected.")
async def sdr_spectrum():
    global _latest_spectrum

    if _latest_spectrum:
        return SpectrumData(**_latest_spectrum)

    # Synthetic stub: generate a noise-like spectrum
    import numpy as np

    n = 1024
    center = 433.92e6
    sr = 2e6
    noise = np.random.randn(n) * 3 - 90  # noise floor around -90 dBm
    # Add a synthetic peak
    peak_idx = n // 2 + 30
    noise[peak_idx - 5 : peak_idx + 5] += 25

    freqs = np.linspace(center - sr / 2, center + sr / 2, n)

    return SpectrumData(
        psd_db=noise.tolist(),
        freq_hz=freqs.tolist(),
        center_freq=center,
        sample_rate=sr,
        timestamp=datetime.now(timezone.utc).isoformat(),
        noise_floor_dbm=-90.0,
        peak_power_dbm=float(noise.max()),
    )


@router.get("/recordings", response_model=list[RecordingInfo],
            summary="List SigMF recordings",
            description="Recent SigMF IQ recordings from the NFS archive with file size, duration, center frequency, and signal count.")
async def sdr_recordings(limit: int = Query(20, ge=1, le=100, description="Maximum recordings to return")):
    archive_dir = Path(os.getenv(
        "SDR_ARCHIVE_DIR", "/mnt/nexus-nas/orbital-sigint/raw/hackrf"
    ))

    if not archive_dir.exists():
        return []

    results = []
    meta_files = sorted(archive_dir.glob("*.sigmf-meta"), key=lambda p: p.stat().st_mtime, reverse=True)

    import json

    for meta_path in meta_files[:limit]:
        try:
            with open(meta_path) as f:
                meta = json.load(f)

            data_path = meta_path.with_suffix(".sigmf-data")
            size_mb = data_path.stat().st_size / 1e6 if data_path.exists() else 0

            g = meta.get("global", {})
            sr = g.get("core:sample_rate", 2e6)
            captures = meta.get("captures", [{}])
            annotations = meta.get("annotations", [])

            # Estimate duration from file size
            datatype = g.get("core:datatype", "cf32_le")
            bps = 8 if datatype == "cf32_le" else 4  # bytes per sample
            n_samples = (size_mb * 1e6) / bps if bps else 0
            duration_s = n_samples / sr if sr else 0

            results.append(RecordingInfo(
                filename=meta_path.stem,
                size_mb=round(size_mb, 2),
                duration_s=round(duration_s, 1),
                center_freq=captures[0].get("core:frequency", 0),
                signals_detected=len(annotations),
                timestamp=captures[0].get("core:datetime", ""),
            ))
        except Exception:
            continue

    return results


@router.get("/bearings", response_model=BearingResponse,
            summary="KrakenSDR bearings",
            description="Recent direction-of-arrival bearing estimates and triangulated emitter positions from KrakenSDR.")
async def sdr_bearings():
    global _latest_bearings, _latest_triangulations

    bearings = [BearingInfo(**b) for b in _latest_bearings] if _latest_bearings else []
    tris = [TriangulationInfo(**t) for t in _latest_triangulations] if _latest_triangulations else []

    return BearingResponse(bearings=bearings, triangulations=tris)


@router.post("/capture", response_model=CaptureResponse,
             summary="Schedule manual capture",
             description="Queue an SDR capture task at a specific frequency and duration. "
                         "Requires the SDR orchestrator to be running.")
async def schedule_capture(body: CaptureRequest):
    orch = _get_orchestrator()
    if not orch:
        return CaptureResponse(
            task_id="",
            scheduled=False,
            message="SDR orchestrator not running. Start the orchestrator to schedule captures.",
        )

    from services.sources.sdr_orchestrator import CaptureTask, CaptureMode

    task = CaptureTask(
        task_id=f"manual_{datetime.now().strftime('%H%M%S')}",
        device=body.device,
        center_freq_hz=body.center_freq_hz,
        bandwidth_hz=body.bandwidth_hz,
        duration_seconds=body.duration_seconds,
        mode=CaptureMode.MANUAL,
        priority=50,
    )
    task_id = orch.schedule_task(task)

    return CaptureResponse(
        task_id=task_id,
        scheduled=True,
        message=f"Capture scheduled: {body.center_freq_hz / 1e6:.2f} MHz for {body.duration_seconds}s",
    )


# ---------------------------------------------------------------------------
# Internal helpers for pushing data from sources
# ---------------------------------------------------------------------------

def push_spectrum(data: dict):
    """Called by HackRF source to update latest spectrum for the API."""
    global _latest_spectrum
    _latest_spectrum = data


def push_bearings(bearings: list[dict], triangulations: list[dict]):
    """Called by KrakenSDR source to update latest bearings for the API."""
    global _latest_bearings, _latest_triangulations
    _latest_bearings = bearings
    _latest_triangulations = triangulations
