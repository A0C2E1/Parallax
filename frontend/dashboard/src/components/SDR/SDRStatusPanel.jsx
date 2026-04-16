/**
 * SDRStatusPanel — device status, task queue, recent recordings, scan plan.
 *
 * Compact mode: device names with connection dots.
 * Expanded mode: full task queue, recordings list, scan plan visualization.
 *
 * Data sources:
 *   GET /api/v1/sdr/status
 *   GET /api/v1/sdr/recordings
 */

import { useEffect, useState } from 'react';
import { Radio, ChevronDown, ChevronUp } from 'lucide-react';
import clsx from 'clsx';
import { getSDRStatus, getSDRRecordings } from '../../api/sdr';
import './sdr.css';

const POLL_MS = 5_000;

export default function SDRStatusPanel() {
  const [status, setStatus] = useState(null);
  const [recordings, setRecordings] = useState([]);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    let cancelled = false;

    async function poll() {
      try {
        const [s, r] = await Promise.all([
          getSDRStatus(),
          getSDRRecordings(),
        ]);
        if (cancelled) return;
        setStatus(s);
        setRecordings(r);
      } catch { /* ignore */ }
    }

    poll();
    const id = setInterval(poll, POLL_MS);
    return () => { cancelled = true; clearInterval(id); };
  }, []);

  if (!status) return null;

  const deviceIds = Object.keys(status.devices || {});
  const activeCount = Object.keys(status.active_tasks || {}).length;

  return (
    <div className="sdr-panel">
      <button className="sdr-panel__header" onClick={() => setExpanded((e) => !e)}>
        <Radio size={12} />
        <span>SDR Devices</span>
        <span className="sdr-panel__count">
          {activeCount} active · {status.queue_length ?? 0} queued
        </span>
        {expanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
      </button>

      {expanded ? (
        <div className="sdr-panel__body">
          {/* Device cards */}
          {deviceIds.map((id) => (
            <DeviceCard
              key={id}
              deviceId={id}
              deviceStatus={status.devices[id]}
              activeTask={status.active_tasks?.[id]}
            />
          ))}

          {/* No devices registered */}
          {deviceIds.length === 0 && (
            <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text-muted)' }}>
              No SDR devices registered
            </div>
          )}

          {/* Task queue */}
          {status.queue_length > 0 && <TaskQueue queue={status.queue || []} />}

          {/* Recent recordings */}
          {recordings.length > 0 && <RecordingsList recordings={recordings} />}

          {/* Scan plan visual */}
          {status.scan_plan && <ScanPlanBars plan={status.scan_plan} />}
        </div>
      ) : (
        <div className="csi-panel__compact">
          {deviceIds.map((id) => (
            <CompactDevice
              key={id}
              deviceId={id}
              deviceStatus={status.devices[id]}
              active={!!status.active_tasks?.[id]}
            />
          ))}
        </div>
      )}
    </div>
  );
}

/* ----- Compact row ----- */

function CompactDevice({ deviceId, deviceStatus, active }) {
  const statusClass = active
    ? 'sdr-device__status--active'
    : deviceStatus === 'idle'
      ? 'sdr-device__status--idle'
      : 'sdr-device__status--offline';

  return (
    <div className="csi-compact">
      <span className="csi-compact__id">{formatDeviceName(deviceId)}</span>
      <span className={clsx('sdr-device__status', statusClass)} />
    </div>
  );
}

/* ----- Full device card ----- */

function DeviceCard({ deviceId, deviceStatus, activeTask }) {
  const active = !!activeTask;
  const statusClass = active
    ? 'sdr-device__status--active'
    : deviceStatus === 'idle'
      ? 'sdr-device__status--idle'
      : 'sdr-device__status--offline';

  return (
    <div className="sdr-device">
      <div className="sdr-device__header">
        <span className="sdr-device__name">{formatDeviceName(deviceId)}</span>
        <span className={clsx('sdr-device__status', statusClass)} />
      </div>
      {active ? (
        <div className="sdr-device__task">
          Capturing <span className="sdr-device__freq">
            {(activeTask.center_freq_hz / 1e6).toFixed(2)} MHz
          </span>
          {' · '}
          <span className={clsx('sdr-pill', `sdr-pill--${modeToClass(activeTask.mode)}`)}>
            {activeTask.mode}
          </span>
        </div>
      ) : (
        <div className="sdr-device__task">Idle</div>
      )}
    </div>
  );
}

/* ----- Task queue ----- */

function TaskQueue({ queue }) {
  return (
    <div>
      <div className="sdr-queue__header">Pending Tasks</div>
      {queue.slice(0, 8).map((task, i) => (
        <div key={task.task_id || i} className="sdr-queue__row">
          <span className="sdr-queue__priority">P{task.priority}</span>
          <span className="sdr-queue__freq">{(task.center_freq_hz / 1e6).toFixed(1)} MHz</span>
          <span>{task.duration_seconds}s</span>
          <span className="sdr-queue__mode">
            <span className={clsx('sdr-pill', `sdr-pill--${modeToClass(task.mode)}`)}>
              {task.mode}
            </span>
          </span>
        </div>
      ))}
    </div>
  );
}

/* ----- Recordings list ----- */

function RecordingsList({ recordings }) {
  return (
    <div>
      <div className="sdr-queue__header">Recent Recordings</div>
      {recordings.slice(0, 10).map((rec, i) => (
        <div key={rec.filename || i} className="sdr-recordings__row">
          <span className="sdr-recordings__freq">
            {(rec.center_freq / 1e6).toFixed(0)} MHz
          </span>
          <span className="sdr-recordings__size">{rec.size_mb.toFixed(1)} MB</span>
          <span>{rec.duration_s.toFixed(0)}s</span>
          {rec.signals_detected > 0 && (
            <span className="sdr-recordings__signals">
              {rec.signals_detected} sig
            </span>
          )}
          <span className="sdr-recordings__time">{formatAge(rec.timestamp)}</span>
        </div>
      ))}
    </div>
  );
}

/* ----- Scan plan bars ----- */

function ScanPlanBars({ plan }) {
  if (!plan || plan.length === 0) return null;

  return (
    <div>
      <div className="sdr-queue__header">Scan Plan</div>
      <div className="sdr-scanplan">
        {plan.map((band, i) => (
          <div
            key={i}
            className={clsx('sdr-scanplan__bar', band.active && 'sdr-scanplan__bar--active')}
            style={{ height: `${Math.max(6, band.dwell_pct * 100)}%` }}
            title={`${band.label}: ${(band.center_freq / 1e6).toFixed(0)} MHz`}
          />
        ))}
      </div>
    </div>
  );
}

/* ----- Helpers ----- */

function formatDeviceName(id) {
  return id.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

function modeToClass(mode) {
  if (!mode) return 'routine';
  if (mode.includes('anomaly')) return 'anomaly';
  if (mode.includes('satellite')) return 'satellite';
  if (mode.includes('manual')) return 'manual';
  return 'routine';
}

function formatAge(ts) {
  if (!ts) return '';
  const diff = Date.now() - new Date(ts).getTime();
  const mins = Math.floor(diff / 60_000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}
