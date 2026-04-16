/**
 * useSavedViews — manage bookmarked map views with localStorage persistence.
 *
 * A saved view captures: map position, active layers, timeline range,
 * filters, and panel states. Views persist across browser sessions.
 *
 * Ships with 4 default views that cannot be deleted.
 */

import { useState, useCallback } from 'react';
import useStore from '../store';

const STORAGE_KEY = 'orbital-saved-views';

// ---------------------------------------------------------------------------
// Default views (shipped with the app)
// ---------------------------------------------------------------------------

const DEFAULT_VIEWS = [
  {
    id: 'default-global',
    name: 'Global Overview',
    builtIn: true,
    savedAt: '2026-01-01T00:00:00Z',
    mapState: { center: [35.0, 20.0], zoom: 2.5, bearing: 0, pitch: 0 },
    layers: {
      conflict: true, thermal: true, orbital: true, historical: true,
      flights: false, maritime: false, radiation: false, gps_jamming: false,
      csi: false, rf: false,
    },
    timelineRange: { start: null, end: null },
    filters: {},
  },
  {
    id: 'default-mideast',
    name: 'Middle East Focus',
    builtIn: true,
    savedAt: '2026-01-01T00:00:00Z',
    mapState: { center: [42.0, 33.0], zoom: 5, bearing: 0, pitch: 0 },
    layers: {
      conflict: true, thermal: true, orbital: true, historical: true,
      flights: true, maritime: false, radiation: false, gps_jamming: true,
      csi: false, rf: false,
    },
    timelineRange: { start: null, end: null },
    filters: {},
  },
  {
    id: 'default-sensors',
    name: 'Local Sensors',
    builtIn: true,
    savedAt: '2026-01-01T00:00:00Z',
    mapState: { center: [35.5, 33.5], zoom: 14, bearing: 0, pitch: 0 },
    layers: {
      conflict: false, thermal: false, orbital: false, historical: false,
      flights: false, maritime: false, radiation: false, gps_jamming: false,
      csi: true, rf: true,
    },
    timelineRange: { start: null, end: null },
    filters: {},
  },
  {
    id: 'default-flash',
    name: 'FLASH Alerts Only',
    builtIn: true,
    savedAt: '2026-01-01T00:00:00Z',
    mapState: { center: [35.0, 33.0], zoom: 5, bearing: 0, pitch: 0 },
    layers: {
      conflict: true, thermal: true, orbital: true, historical: false,
      flights: false, maritime: false, radiation: false, gps_jamming: false,
      csi: false, rf: false,
    },
    timelineRange: { start: null, end: null },
    filters: { alert_tier: 'flash' },
  },
];

// ---------------------------------------------------------------------------
// Hook
// ---------------------------------------------------------------------------

export default function useSavedViews() {
  const [views, setViews] = useState(() => {
    try {
      const stored = localStorage.getItem(STORAGE_KEY);
      if (stored) {
        const user = JSON.parse(stored);
        // Merge defaults with user views (defaults always first)
        return [...DEFAULT_VIEWS, ...user.filter((v) => !v.builtIn)];
      }
    } catch { /* ignore corrupt storage */ }
    return [...DEFAULT_VIEWS];
  });

  // Persist only user-created views
  const persist = useCallback((updated) => {
    const userOnly = updated.filter((v) => !v.builtIn);
    localStorage.setItem(STORAGE_KEY, JSON.stringify(userOnly));
  }, []);

  /**
   * Save the current application state as a named view.
   */
  const saveView = useCallback((name) => {
    const store = useStore.getState();
    const view = {
      id: crypto.randomUUID(),
      name,
      builtIn: false,
      savedAt: new Date().toISOString(),
      mapState: { ...store.mapState },
      layers: { ...store.layers },
      timelineRange: {
        start: store.timelineRange.start?.toISOString() || null,
        end: store.timelineRange.end?.toISOString() || null,
      },
      filters: {},
    };

    const updated = [...views, view];
    setViews(updated);
    persist(updated);
    return view;
  }, [views, persist]);

  /**
   * Restore a saved view by applying all captured state.
   */
  const restoreView = useCallback((viewId) => {
    const view = views.find((v) => v.id === viewId);
    if (!view) return;

    const store = useStore.getState();

    // Map position
    store.setMapState(view.mapState);

    // Layer toggles — match each layer to the saved state
    for (const [layerId, shouldBeEnabled] of Object.entries(view.layers)) {
      const currentlyEnabled = store.layers[layerId];
      if (currentlyEnabled !== shouldBeEnabled) {
        store.toggleLayer(layerId);
      }
    }

    // Timeline range
    if (view.timelineRange.start && view.timelineRange.end) {
      store.setTimelineRange(
        new Date(view.timelineRange.start),
        new Date(view.timelineRange.end),
      );
    }

    // Dispatch map flyTo event
    window.dispatchEvent(new CustomEvent('orbital:view-restore', { detail: view }));
  }, [views]);

  /**
   * Delete a user-created view (built-in views cannot be deleted).
   */
  const deleteView = useCallback((viewId) => {
    const view = views.find((v) => v.id === viewId);
    if (!view || view.builtIn) return;

    const updated = views.filter((v) => v.id !== viewId);
    setViews(updated);
    persist(updated);
  }, [views, persist]);

  /**
   * Rename a view.
   */
  const renameView = useCallback((viewId, newName) => {
    const updated = views.map((v) =>
      v.id === viewId ? { ...v, name: newName } : v,
    );
    setViews(updated);
    persist(updated);
  }, [views, persist]);

  /**
   * Restore the Nth view (0-indexed) — for Ctrl+1..5 shortcuts.
   */
  const restoreByIndex = useCallback((index) => {
    if (index >= 0 && index < views.length) {
      restoreView(views[index].id);
    }
  }, [views, restoreView]);

  return { views, saveView, restoreView, deleteView, renameView, restoreByIndex };
}
