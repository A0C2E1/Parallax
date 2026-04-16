/**
 * App — root application shell with responsive CSS Grid layout.
 *
 * Code-split: core components (TopBar, Map) load immediately.
 * Heavy components (Sidebar, Timeline, Evidence, overlays) load on demand
 * via React.lazy + Suspense with lightweight spinner fallbacks.
 *
 * Press '?' to see all keyboard shortcuts.
 */

import { Suspense, lazy, useEffect, useCallback, useState, useRef } from 'react';
import clsx from 'clsx';
import useStore from './store';
import useWebSocket from './hooks/useWebSocket';
import useReplay from './hooks/useReplay';
import useResponsive from './hooks/useResponsive';
import useKeyboardShortcuts from './hooks/useKeyboardShortcuts';
import AccessibilityProvider from './components/Accessibility/AccessibilityProvider';
import LoadingFallback from './components/Loading/LoadingFallback';

// Core components — load immediately (critical rendering path)
import TopBar from './components/TopBar/TopBar';
import MapView from './components/Map/MapView';

// Heavy components — load on demand via code splitting
const Sidebar = lazy(() => import('./components/Sidebar/Sidebar'));
const CollapsedSidebar = lazy(() => import('./components/Sidebar/CollapsedSidebar'));
const TimelinePanel = lazy(() => import('./components/Timeline/TimelinePanel'));
const EvidencePanel = lazy(() => import('./components/Evidence/EvidencePanel'));
const ShortcutOverlay = lazy(() => import('./components/Shortcuts/ShortcutOverlay'));

import './styles/layout.css';
import './styles/panels.css';
import './styles/animations.css';
import './styles/accessibility.css';

export default function App() {
  return (
    <AccessibilityProvider>
      <AppShell />
    </AccessibilityProvider>
  );
}

function AppShell() {
  const selectedEvent = useStore((s) => s.selectedEvent);
  const setSelectedEvent = useStore((s) => s.setSelectedEvent);
  const toggleLayer = useStore((s) => s.toggleLayer);
  const stopReplay = useStore((s) => s.stopReplay);
  const setReplaySpeed = useStore((s) => s.setReplaySpeed);
  const advanceReplay = useStore((s) => s.advanceReplay);
  const replay = useStore((s) => s.replay);
  const alerts = useStore((s) => s.alerts);
  const { breakpoint, sidebarMode, isSmall } = useResponsive();

  // Local UI state
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [timelineOpen, setTimelineOpen] = useState(true);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);

  // Alert navigation index
  const alertIndexRef = useRef(-1);

  // Connect hooks
  useWebSocket();
  const { isPlaying, play, pause } = useReplay();

  // Auto-collapse sidebar on medium
  useEffect(() => {
    if (sidebarMode === 'icons') setSidebarCollapsed(true);
    else if (sidebarMode === 'full') setSidebarCollapsed(false);
  }, [sidebarMode]);

  // Close mobile sidebar on breakpoint change
  useEffect(() => {
    if (!isSmall) setSidebarOpen(false);
  }, [isSmall]);

  // ------------------------------------------------------------------
  // Centralized keyboard shortcut handler
  // ------------------------------------------------------------------
  const handleShortcutAction = useCallback(
    (action) => {
      // -- Panels --
      if (action === 'toggleSidebar') {
        if (isSmall) setSidebarOpen((o) => !o);
        else setSidebarCollapsed((c) => !c);
      }
      else if (action === 'toggleTimeline') {
        setTimelineOpen((o) => !o);
      }
      else if (action === 'closeEvidence') {
        if (shortcutsOpen) setShortcutsOpen(false);
        else { setSelectedEvent(null); setSidebarOpen(false); }
      }
      else if (action === 'toggleArchitecture' || action === 'toggleNodeHealth' || action === 'toggleEvaluation') {
        window.dispatchEvent(new CustomEvent('orbital:panel', { detail: action }));
      }

      // -- Replay --
      else if (action === 'toggleReplay') { isPlaying ? pause() : play(); }
      else if (action === 'replayForward') advanceReplay(60_000);
      else if (action === 'replayBackward') advanceReplay(-60_000);
      else if (action === 'replaySpeedUp') {
        const speeds = [1, 2, 5, 10];
        const idx = speeds.indexOf(replay.speed);
        if (idx < speeds.length - 1) setReplaySpeed(speeds[idx + 1]);
      }
      else if (action === 'replaySlowDown') {
        const speeds = [1, 2, 5, 10];
        const idx = speeds.indexOf(replay.speed);
        if (idx > 0) setReplaySpeed(speeds[idx - 1]);
      }
      else if (action === 'goLive') stopReplay();

      // -- Map --
      else if (action === 'zoomIn' || action === 'zoomOut' || action === 'goHome' || action === 'fitBounds') {
        window.dispatchEvent(new CustomEvent('orbital:map', { detail: action }));
      }

      // -- Alerts --
      else if (action === 'nextAlert') {
        if (alerts.length > 0) {
          alertIndexRef.current = Math.min(alertIndexRef.current + 1, alerts.length - 1);
          setSelectedEvent(alerts[alertIndexRef.current]);
        }
      }
      else if (action === 'prevAlert') {
        if (alerts.length > 0) {
          alertIndexRef.current = Math.max(alertIndexRef.current - 1, 0);
          setSelectedEvent(alerts[alertIndexRef.current]);
        }
      }
      else if (action === 'reviewAlert' || action === 'dismissAlert') {
        // Placeholder — integrate with workflow API
      }

      // -- Layer toggles --
      else if (action.startsWith('toggleLayer:')) {
        toggleLayer(action.split(':')[1]);
      }

      // -- System --
      else if (action === 'showShortcuts') {
        setShortcutsOpen((o) => !o);
      }
    },
    [
      isPlaying, play, pause, isSmall, setSelectedEvent, toggleLayer,
      stopReplay, setReplaySpeed, advanceReplay, replay.speed, alerts,
      shortcutsOpen,
    ],
  );

  useKeyboardShortcuts(handleShortcutAction);

  // ------------------------------------------------------------------
  // Render
  // ------------------------------------------------------------------

  const evidenceOpen = selectedEvent !== null;

  const layoutClasses = clsx('app-layout', {
    'app-layout--sidebar-collapsed': sidebarCollapsed || sidebarMode === 'icons',
    'app-layout--evidence-open': evidenceOpen,
    'app-layout--timeline-collapsed': !timelineOpen && !isSmall,
    'app-layout--sidebar-open': sidebarOpen && isSmall,
    'app-layout--timeline-open': timelineOpen && isSmall,
  });

  return (
    <div className={layoutClasses} role="application" aria-label="Orbital SIGINT Systems dashboard">
      {/* Skip navigation for keyboard users */}
      <a className="skip-link" href="#map-region">Skip to map</a>

      {/* TopBar — always full width, loads immediately */}
      <div className="area-topbar" role="banner">
        <TopBar
          compact={isSmall}
          onMenuClick={() => setSidebarOpen((o) => !o)}
          onTimelineToggle={() => setTimelineOpen((o) => !o)}
          timelineOpen={timelineOpen}
        />
      </div>

      {/* Sidebar — lazy loaded */}
      <div className="area-sidebar" role="complementary" aria-label="Data layers and alert feed">
        <Suspense fallback={<LoadingFallback label="Sidebar" />}>
          {sidebarMode === 'full' && !sidebarCollapsed ? (
            <Sidebar onCollapse={() => setSidebarCollapsed(true)} />
          ) : sidebarMode === 'icons' || sidebarCollapsed ? (
            <CollapsedSidebar />
          ) : isSmall ? (
            <Sidebar onCollapse={() => setSidebarOpen(false)} />
          ) : null}
        </Suspense>
      </div>

      {/* Mobile sidebar backdrop */}
      {isSmall && sidebarOpen && (
        <div className="sidebar-backdrop" onClick={() => setSidebarOpen(false)} />
      )}

      {/* Map — loads immediately (critical rendering path) */}
      <div className="area-map" id="map-region" role="region" aria-label="Intelligence map showing events and sensor data">
        <MapView />
      </div>

      {/* Timeline — lazy loaded */}
      {(!isSmall || timelineOpen) && (
        <div className="area-timeline" role="region" aria-label="Timeline and replay controls">
          <Suspense fallback={<LoadingFallback label="Timeline" />}>
            <TimelinePanel compact={breakpoint !== 'large'} />
          </Suspense>
        </div>
      )}

      {/* Evidence panel — lazy loaded */}
      {evidenceOpen && (
        <div className="area-evidence" role="dialog" aria-label="Event evidence detail" aria-modal={isSmall}>
          <Suspense fallback={<LoadingFallback label="Evidence" />}>
            <EvidencePanel compact={isSmall} />
          </Suspense>
        </div>
      )}

      {/* Keyboard shortcut overlay — lazy loaded */}
      {shortcutsOpen && (
        <Suspense fallback={null}>
          <ShortcutOverlay onClose={() => setShortcutsOpen(false)} />
        </Suspense>
      )}
    </div>
  );
}
