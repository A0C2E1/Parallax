"""Tests for the SDR device orchestration service."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services.sources.sdr_orchestrator import CaptureMode, CaptureTask, SDROrchestrator


@pytest.fixture
def orch():
    o = SDROrchestrator()
    o.register_device("hackrf", "sdr_hackrf", {"freq_range": [1e6, 6e9]})
    return o


class TestRegisterDevice:
    def test_device_in_status(self, orch):
        status = orch.get_status()
        assert "hackrf" in status["devices"]
        assert status["devices"]["hackrf"] == "idle"

    def test_multiple_devices(self, orch):
        orch.register_device("krakensdr", "sdr_kraken", {"channels": 5})
        status = orch.get_status()
        assert len(status["devices"]) == 2


class TestScheduleTask:
    def test_task_in_queue(self, orch):
        task = CaptureTask(
            task_id="test_1",
            device="hackrf",
            center_freq_hz=433.92e6,
            bandwidth_hz=2e6,
            duration_seconds=5.0,
            mode=CaptureMode.ROUTINE_SCAN,
        )
        orch.schedule_task(task)

        status = orch.get_status()
        assert status["queue_length"] == 1

    def test_routine_scan_schedule(self, orch):
        scan_plan = [
            {"center_freq": 433.92e6, "bandwidth": 2e6, "label": "ISM 433", "dwell_seconds": 5},
            {"center_freq": 868e6, "bandwidth": 2e6, "label": "ISM 868", "dwell_seconds": 5},
        ]
        orch.schedule_routine_scan(scan_plan, device="hackrf")

        status = orch.get_status()
        assert status["queue_length"] == 2


class TestPriorityOrdering:
    def test_high_priority_first(self, orch):
        low = CaptureTask(
            task_id="low", device="hackrf",
            center_freq_hz=100e6, bandwidth_hz=2e6, duration_seconds=5,
            mode=CaptureMode.ROUTINE_SCAN, priority=100,
        )
        high = CaptureTask(
            task_id="high", device="hackrf",
            center_freq_hz=200e6, bandwidth_hz=2e6, duration_seconds=5,
            mode=CaptureMode.ANOMALY_FOLLOWUP, priority=10,
        )

        orch.schedule_task(low)
        orch.schedule_task(high)

        # Queue should be sorted: high priority (lower number) first
        assert orch._task_queue[0].task_id == "high"
        assert orch._task_queue[1].task_id == "low"

    def test_anomaly_followup_scheduling(self, orch):
        orch.schedule_anomaly_followup(frequency_hz=433.92e6, device="hackrf", duration_seconds=30)

        assert orch._task_queue[0].mode == CaptureMode.ANOMALY_FOLLOWUP
        assert orch._task_queue[0].priority == 10
        assert orch._task_queue[0].center_freq_hz == 433.92e6


class TestSatellitePass:
    def test_satellite_pass_scheduling(self, orch):
        start_time = datetime(2025, 6, 1, 12, 0, tzinfo=timezone.utc)
        orch.schedule_satellite_pass(
            satellite_name="ISS",
            frequency_hz=145.8e6,
            start_time=start_time,
            duration_seconds=600,
            device="hackrf",
        )

        task = orch._task_queue[0]
        assert task.mode == CaptureMode.SATELLITE_PASS
        assert task.priority == 20
        assert task.scheduled_at == start_time
        assert task.metadata["satellite"] == "ISS"


class TestStatus:
    def test_initial_status(self, orch):
        status = orch.get_status()
        assert status["queue_length"] == 0
        assert status["completed_count"] == 0
        assert len(status["active_tasks"]) == 0

    def test_stop(self, orch):
        orch._running = True
        orch.stop()
        assert orch._running is False
