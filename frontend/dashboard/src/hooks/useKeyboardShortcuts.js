/**
 * useKeyboardShortcuts — centralized keyboard shortcut system.
 *
 * Registers all shortcuts on document keydown, dispatches actions to
 * callback handlers, and exposes the shortcut map for the overlay UI.
 *
 * Shortcuts are suppressed when focus is in input/textarea/select elements.
 * Modifier keys (Ctrl, Shift, Alt) are supported via key encoding.
 */

import { useEffect, useCallback } from 'react';

// ---------------------------------------------------------------------------
// Shortcut definitions
// ---------------------------------------------------------------------------

export const SHORTCUTS = {
  // Panels
  'l':          { action: 'toggleSidebar',      label: 'Toggle sidebar',        category: 'Panels' },
  't':          { action: 'toggleTimeline',      label: 'Toggle timeline',       category: 'Panels' },
  'Escape':     { action: 'closeEvidence',       label: 'Close panel / cancel',  category: 'Panels' },
  'a':          { action: 'toggleArchitecture',  label: 'Architecture view',     category: 'Panels' },
  'n':          { action: 'toggleNodeHealth',    label: 'Node health',           category: 'Panels' },
  'e':          { action: 'toggleEvaluation',    label: 'Evaluation view',       category: 'Panels' },

  // Replay
  ' ':          { action: 'toggleReplay',        label: 'Play / Pause replay',   category: 'Replay' },
  'ArrowRight': { action: 'replayForward',       label: 'Step forward',          category: 'Replay' },
  'ArrowLeft':  { action: 'replayBackward',      label: 'Step backward',         category: 'Replay' },
  ']':          { action: 'replaySpeedUp',       label: 'Speed up replay',       category: 'Replay' },
  '[':          { action: 'replaySlowDown',      label: 'Slow down replay',      category: 'Replay' },
  'g':          { action: 'goLive',              label: 'Go live (exit replay)', category: 'Replay' },

  // Map
  '+':          { action: 'zoomIn',              label: 'Zoom in',               category: 'Map' },
  '=':          { action: 'zoomIn',              label: 'Zoom in',               category: 'Map', hidden: true },
  '-':          { action: 'zoomOut',             label: 'Zoom out',              category: 'Map' },
  'f':          { action: 'fitBounds',           label: 'Fit all in view',       category: 'Map' },
  'h':          { action: 'goHome',              label: 'Reset map view',        category: 'Map' },

  // Alerts
  'j':          { action: 'nextAlert',           label: 'Next alert',            category: 'Alerts' },
  'k':          { action: 'prevAlert',           label: 'Previous alert',        category: 'Alerts' },
  'r':          { action: 'reviewAlert',         label: 'Mark reviewed',         category: 'Alerts' },
  'd':          { action: 'dismissAlert',        label: 'Dismiss alert',         category: 'Alerts' },

  // Layers (number keys)
  '1':          { action: 'toggleLayer:conflict',   label: 'Toggle conflict',    category: 'Layers' },
  '2':          { action: 'toggleLayer:thermal',    label: 'Toggle thermal',     category: 'Layers' },
  '3':          { action: 'toggleLayer:orbital',    label: 'Toggle orbital',     category: 'Layers' },
  '4':          { action: 'toggleLayer:historical', label: 'Toggle historical',  category: 'Layers' },
  '5':          { action: 'toggleLayer:flights',    label: 'Toggle flights',     category: 'Layers' },
  '6':          { action: 'toggleLayer:maritime',   label: 'Toggle maritime',    category: 'Layers' },
  '7':          { action: 'toggleLayer:radiation',  label: 'Toggle radiation',   category: 'Layers' },
  '8':          { action: 'toggleLayer:csi',        label: 'Toggle CSI',         category: 'Layers' },
  '9':          { action: 'toggleLayer:rf',         label: 'Toggle RF',          category: 'Layers' },

  // System
  '?':          { action: 'showShortcuts',       label: 'Show shortcuts',        category: 'System' },
};

// Build category groups for the overlay (excluding hidden entries)
export const SHORTCUT_GROUPS = (() => {
  const groups = {};
  for (const [key, def] of Object.entries(SHORTCUTS)) {
    if (def.hidden) continue;
    if (!groups[def.category]) groups[def.category] = [];
    groups[def.category].push({ key, ...def });
  }
  return groups;
})();

// Category display order
export const CATEGORY_ORDER = ['Panels', 'Replay', 'Map', 'Alerts', 'Layers', 'System'];

// ---------------------------------------------------------------------------
// Hook
// ---------------------------------------------------------------------------

/**
 * @param {(action: string) => void} onAction — callback invoked with the action string
 */
export default function useKeyboardShortcuts(onAction) {
  const handleKeyDown = useCallback(
    (e) => {
      // Don't capture when typing in form elements
      const tag = e.target.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (e.target.isContentEditable) return;

      // Build the key identifier
      let key = e.key;

      // Normalize Shift+/ → ?
      if (e.shiftKey && key === '/') key = '?';
      // Normalize Shift+= → +
      if (e.shiftKey && key === '=') key = '+';

      // Handle Ctrl combinations
      if (e.ctrlKey || e.metaKey) {
        key = `Ctrl+${key}`;
      }

      const shortcut = SHORTCUTS[key];
      if (!shortcut) return;

      // Prevent default for known shortcuts
      if (key === ' ' || key === '/' || key === '?' || key.startsWith('Arrow')) {
        e.preventDefault();
      }

      onAction(shortcut.action);
    },
    [onAction],
  );

  useEffect(() => {
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [handleKeyDown]);
}
