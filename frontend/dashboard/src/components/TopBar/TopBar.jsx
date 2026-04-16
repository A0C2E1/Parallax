/**
 * TopBar — fixed 48 px header with system status, clock, and controls.
 */

import { useState, useEffect, useCallback } from 'react';
import { format } from 'date-fns';
import { Radio, Settings, Activity, Server, BarChart3, Cpu, Layers, Repeat, HardDrive } from 'lucide-react';
import clsx from 'clsx';
import useStore from '../../store';
import useTheme from '../../hooks/useTheme';
import useNotifications from '../../hooks/useNotifications';
import LatencyIndicator from './LatencyIndicator';
import NotificationBanner from './NotificationBanner';
import EvalDashboard from '../Evaluation/EvalDashboard';
import NodeHealthPanel from '../NodeHealth/NodeHealthPanel';
import ArchitectureView from '../Architecture/ArchitectureView';
import SettingsPanel from '../Settings/SettingsPanel';
import SavedViews from '../Views/SavedViews';
import PatternLibraryPanel from '../Patterns/PatternLibraryPanel';
import RecurrencePanel from '../Recurrence/RecurrencePanel';
import ArchiveBrowser from '../Archive/ArchiveBrowser';
import './topbar.css';

export default function TopBar() {
  const wsConnected = useStore((s) => s.wsConnected);
  const replay = useStore((s) => s.replay);
  const tickClock = useStore((s) => s.tickClock);
  const utcTime = useStore((s) => s.utcTime);

  const [healthOpen, setHealthOpen] = useState(false);
  const [evalOpen, setEvalOpen] = useState(false);
  const [archOpen, setArchOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [patternsOpen, setPatternsOpen] = useState(false);
  const [recurrenceOpen, setRecurrenceOpen] = useState(false);
  const [archiveOpen, setArchiveOpen] = useState(false);
  const { themeId, setTheme } = useTheme();
  const {
    permission: notifPermission, settings: notifSettings, showBanner,
    requestPermission, dismissBanner, updateSettings: updateNotifSettings, sendTest,
  } = useNotifications();

  // Listen for keyboard shortcut panel toggle events
  useEffect(() => {
    const handler = (e) => {
      const action = e.detail;
      if (action === 'toggleArchitecture') setArchOpen((o) => !o);
      else if (action === 'toggleNodeHealth') setHealthOpen((o) => !o);
      else if (action === 'toggleEvaluation') setEvalOpen((o) => !o);
      else if (action === 'togglePatterns') setPatternsOpen((o) => !o);
      else if (action === 'toggleRecurrence') setRecurrenceOpen((o) => !o);
      else if (action === 'toggleArchive') setArchiveOpen((o) => !o);
    };
    window.addEventListener('orbital:panel', handler);
    return () => window.removeEventListener('orbital:panel', handler);
  }, []);

  // Tick the store clock every second
  useEffect(() => {
    const id = setInterval(tickClock, 1000);
    return () => clearInterval(id);
  }, [tickClock]);

  const isLive = !replay.active;
  const displayTime = replay.active && replay.currentTime ? replay.currentTime : utcTime;

  return (
    <>
      <header className="topbar">
        {/* ----- Left: Brand ----- */}
        <div className="topbar__brand">
          <Radio size={16} className="topbar__brand-icon" />
          <span className="topbar__title">ORBITAL SIGINT</span>
          <span className="topbar__version">v0.1</span>
        </div>

        {/* ----- Center: Mode indicator ----- */}
        <div className="topbar__center">
          <span
            className={clsx('topbar__mode', {
              'topbar__mode--live': isLive,
              'topbar__mode--replay': !isLive,
            })}
          >
            <span className="topbar__mode-dot" />
            {isLive ? 'LIVE' : 'REPLAY'}
          </span>
        </div>

        {/* ----- Right: Status + Controls ----- */}
        <div className="topbar__right">
          {/* Saved views */}
          <SavedViews />

          {/* WebSocket status */}
          <span
            className={clsx('topbar__ws', {
              'topbar__ws--ok': wsConnected,
              'topbar__ws--err': !wsConnected,
            })}
            title={wsConnected ? 'WebSocket connected' : 'WebSocket disconnected'}
          >
            <span className="topbar__ws-dot" />
            {wsConnected ? 'WS' : 'OFFLINE'}
          </span>

          {/* Pipeline latency */}
          <LatencyIndicator />

          {/* Sweep status */}
          <SweepBadge />

          {/* UTC clock */}
          <time className="topbar__clock" dateTime={displayTime.toISOString()}>
            {format(displayTime, 'HH:mm:ss')}
            <span className="topbar__clock-z">Z</span>
          </time>

          {/* Node health button */}
          <button
            className="topbar__btn"
            onClick={() => setHealthOpen(true)}
            title="Cluster status"
          >
            <Server size={15} />
          </button>

          {/* Architecture diagram */}
          <button
            className="topbar__btn"
            onClick={() => setArchOpen(true)}
            title="System architecture"
          >
            <Cpu size={15} />
          </button>

          {/* Evaluation dashboard */}
          <button
            className="topbar__btn"
            onClick={() => setEvalOpen(true)}
            title="Evaluation metrics"
          >
            <BarChart3 size={15} />
          </button>

          {/* Pattern library */}
          <button
            className="topbar__btn"
            onClick={() => setPatternsOpen(true)}
            title="Pattern library"
          >
            <Layers size={15} />
          </button>

          {/* Recurrence patterns */}
          <button
            className="topbar__btn"
            onClick={() => setRecurrenceOpen(true)}
            title="Recurring patterns"
          >
            <Repeat size={15} />
          </button>

          {/* Archive browser */}
          <button
            className="topbar__btn"
            onClick={() => setArchiveOpen(true)}
            title="IPFS archives"
          >
            <HardDrive size={15} />
          </button>

          {/* Settings (with theme picker) */}
          <button
            className="topbar__btn"
            onClick={() => setSettingsOpen(true)}
            title="Settings"
          >
            <Settings size={15} />
          </button>
        </div>
      </header>

      {showBanner && (
        <NotificationBanner
          onEnable={requestPermission}
          onDismiss={dismissBanner}
        />
      )}

      {healthOpen && <NodeHealthPanel onClose={() => setHealthOpen(false)} />}
      {evalOpen && <EvalDashboard onClose={() => setEvalOpen(false)} />}
      {archOpen && <ArchitectureView onClose={() => setArchOpen(false)} />}
      {patternsOpen && <PatternLibraryPanel onClose={() => setPatternsOpen(false)} />}
      {recurrenceOpen && <RecurrencePanel onClose={() => setRecurrenceOpen(false)} />}
      {archiveOpen && <ArchiveBrowser onClose={() => setArchiveOpen(false)} />}
      {settingsOpen && (
        <SettingsPanel
          currentThemeId={themeId}
          onThemeChange={setTheme}
          notifPermission={notifPermission}
          notifSettings={notifSettings}
          onNotifUpdate={updateNotifSettings}
          onNotifRequestPermission={requestPermission}
          onNotifTest={sendTest}
          onClose={() => setSettingsOpen(false)}
        />
      )}
    </>
  );
}

/* ------------------------------------------------------------------
 * Sweep status badge (last sweep info)
 * ---------------------------------------------------------------- */
function SweepBadge() {
  const [sweep, setSweep] = useState(null);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const { getSweeps } = await import('../../api/client');
        const data = await getSweeps(1);
        if (!cancelled && data.length > 0) setSweep(data[0]);
      } catch { /* ignore */ }
    }
    load();
    const id = setInterval(load, 30_000);
    return () => { cancelled = true; clearInterval(id); };
  }, []);

  if (!sweep) return null;

  const ago = sweep.completed_at
    ? `${Math.round((Date.now() - new Date(sweep.completed_at).getTime()) / 60_000)}m ago`
    : 'running';

  return (
    <span className="topbar__sweep" title={`Last sweep: ${sweep.sweep_id}`}>
      <Activity size={12} />
      <span>{sweep.observation_count ?? 0} obs</span>
      <span className="topbar__sweep-ago">{ago}</span>
    </span>
  );
}
