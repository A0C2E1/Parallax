"""SDR Device Orchestration Service.

Manages multiple SDR devices (HackRF, KrakenSDR, future devices) and coordinates:
- Scan scheduling: which frequencies to monitor and when
- Priority capture: interrupt routine scanning for high-priority targets
- Device allocation: prevent conflicts when multiple sources want the same SDR
- Capture queue: ordered list of pending capture tasks
- Recording management: start/stop SigMF recordings based on events

Follows Ground Station patterns for observation scheduling.
"""

import asyncio
import logging
from datetime import datetime, timezone, timedelta
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class CaptureMode(str, Enum):
    ROUTINE_SCAN = "routine_scan"
    ANOMALY_FOLLOWUP = "anomaly_followup"
    SATELLITE_PASS = "satellite_pass"
    MANUAL = "manual"


@dataclass
class CaptureTask:
    """A scheduled or pending capture task."""
    task_id: str
    device: str  # "hackrf", "krakensdr"
    center_freq_hz: float
    bandwidth_hz: float
    duration_seconds: float
    mode: CaptureMode
    priority: int = 100  # Lower = higher priority
    scheduled_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    status: str = "pending"  # pending, active, completed, failed, preempted
    archive_sigmf: bool = True
    metadata: dict = field(default_factory=dict)


class SDROrchestrator:
    """Coordinates SDR device usage across the system."""

    def __init__(self):
        self.logger = logging.getLogger("sdr_orchestrator")
        self._devices: dict[str, dict] = {}
        self._task_queue: list[CaptureTask] = []
        self._active_tasks: dict[str, CaptureTask] = {}  # device -> active task
        self._completed_tasks: list[CaptureTask] = []
        self._running = False

    def register_device(self, device_id: str, device_type: str, capabilities: dict):
        """Register an SDR device with the orchestrator."""
        self._devices[device_id] = {
            "type": device_type,
            "capabilities": capabilities,
            "status": "idle",
            "registered_at": datetime.now(timezone.utc),
        }
        self.logger.info(f"Registered SDR device: {device_id} ({device_type})")

    def schedule_task(self, task: CaptureTask) -> str:
        """Add a capture task to the queue."""
        self._task_queue.append(task)
        self._task_queue.sort(key=lambda t: t.priority)
        self.logger.info(
            f"Scheduled task {task.task_id}: {task.device} @ "
            f"{task.center_freq_hz / 1e6:.1f}MHz ({task.mode.value})"
        )
        return task.task_id

    def schedule_routine_scan(self, scan_plan: list[dict], device: str = "hackrf"):
        """Schedule routine scan plan as repeating tasks."""
        for i, scan in enumerate(scan_plan):
            task = CaptureTask(
                task_id=f"routine_{device}_{i}",
                device=device,
                center_freq_hz=scan["center_freq"],
                bandwidth_hz=scan.get("bandwidth", 2e6),
                duration_seconds=scan.get("dwell_seconds", 5),
                mode=CaptureMode.ROUTINE_SCAN,
                priority=100,
                metadata={"label": scan.get("label", "")},
            )
            self.schedule_task(task)

    def schedule_anomaly_followup(self, frequency_hz: float, device: str = "hackrf",
                                  duration_seconds: float = 30.0):
        """Schedule high-priority capture following an anomaly detection."""
        task = CaptureTask(
            task_id=f"anomaly_{datetime.now().strftime('%H%M%S')}",
            device=device,
            center_freq_hz=frequency_hz,
            bandwidth_hz=2e6,
            duration_seconds=duration_seconds,
            mode=CaptureMode.ANOMALY_FOLLOWUP,
            priority=10,  # High priority
            archive_sigmf=True,
            metadata={"trigger": "anomaly_detection"},
        )
        self.schedule_task(task)
        self.logger.info(f"Anomaly followup scheduled: {frequency_hz / 1e6:.1f}MHz for {duration_seconds}s")

    def schedule_satellite_pass(self, satellite_name: str, frequency_hz: float,
                                start_time: datetime, duration_seconds: float,
                                device: str = "hackrf"):
        """Schedule capture during a satellite pass (Ground Station pattern)."""
        task = CaptureTask(
            task_id=f"sat_{satellite_name}_{start_time.strftime('%H%M')}",
            device=device,
            center_freq_hz=frequency_hz,
            bandwidth_hz=min(20e6, 2e6),  # Wide for satellite, narrow default
            duration_seconds=duration_seconds,
            mode=CaptureMode.SATELLITE_PASS,
            priority=20,  # Medium-high priority
            scheduled_at=start_time,
            archive_sigmf=True,
            metadata={"satellite": satellite_name},
        )
        self.schedule_task(task)

    async def run(self):
        """Main orchestration loop."""
        self._running = True
        self.logger.info("SDR orchestrator started")

        while self._running:
            await self._process_queue()
            await asyncio.sleep(1.0)

    async def _process_queue(self):
        """Process pending tasks from the queue."""
        if not self._task_queue:
            return

        now = datetime.now(timezone.utc)

        for task in self._task_queue[:]:
            device_id = task.device

            # Check if device is available
            if device_id in self._active_tasks:
                active = self._active_tasks[device_id]
                # Preempt if new task has higher priority (lower number)
                if task.priority < active.priority:
                    self.logger.info(f"Preempting {active.task_id} for {task.task_id}")
                    active.status = "preempted"
                    self._completed_tasks.append(active)
                    del self._active_tasks[device_id]
                else:
                    continue  # Device busy, skip

            # Check if scheduled time has arrived
            if task.scheduled_at and task.scheduled_at > now:
                continue

            # Start the task
            task.started_at = now
            task.status = "active"
            self._active_tasks[device_id] = task
            self._task_queue.remove(task)
            self.logger.debug(f"Started task {task.task_id}")

            # Auto-complete after duration
            asyncio.create_task(self._complete_after(task))

    async def _complete_after(self, task: CaptureTask):
        """Mark task complete after its duration."""
        await asyncio.sleep(task.duration_seconds)
        if task.status == "active":
            task.status = "completed"
            task.completed_at = datetime.now(timezone.utc)
            device_id = task.device
            if device_id in self._active_tasks and self._active_tasks[device_id] is task:
                del self._active_tasks[device_id]
            self._completed_tasks.append(task)

    def get_status(self) -> dict:
        """Get current orchestrator status."""
        return {
            "devices": {k: v["status"] for k, v in self._devices.items()},
            "queue_length": len(self._task_queue),
            "active_tasks": {k: v.task_id for k, v in self._active_tasks.items()},
            "completed_count": len(self._completed_tasks),
        }

    def stop(self):
        self._running = False
