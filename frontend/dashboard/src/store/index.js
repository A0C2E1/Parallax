/**
 * Zustand store — single global state tree for the Orbital SIGINT dashboard.
 *
 * Slices: map viewport, layer visibility, observations, events, historical,
 * ISS positions, alerts, nodes, timeline, replay, WebSocket status.
 */

import { create } from 'zustand';
import {
  getObservations,
  getEvents,
  getHistoricalEvents,
  getObservations as getISSObservations,
  getNodes,
  getHealth,
  getRules,
  getRulesStats,
  getDelta,
  getDelta,
  toggleRule as apiToggleRule,
} from '../api/client';

const useStore = create((set, get) => ({
  // -----------------------------------------------------------------------
  // Map viewport
  // -----------------------------------------------------------------------
  mapState: {
    center: [35.0, 33.0], // Middle East default
    zoom: 5,
    bearing: 0,
    pitch: 0,
  },
  setMapState: (patch) =>
    set((s) => ({ mapState: { ...s.mapState, ...patch } })),

  // -----------------------------------------------------------------------
  // Data layer visibility
  // -----------------------------------------------------------------------
  layers: {
    conflict: true,
    thermal: true,
    orbital: true,
    flights: false,
    maritime: false,
    radiation: false,
    gps_jamming: false,
    csi: false,
    rf: false,
    historical: true,
  },
  toggleLayer: (layerId) =>
    set((s) => ({
      layers: { ...s.layers, [layerId]: !s.layers[layerId] },
    })),
  setLayer: (layerId, visible) =>
    set((s) => ({
      layers: { ...s.layers, [layerId]: visible },
    })),

  // -----------------------------------------------------------------------
  // Observations
  // -----------------------------------------------------------------------
  observations: [],
  observationsLoading: false,
  fetchObservations: async (filters = {}) => {
    set({ observationsLoading: true });
    try {
      const data = await getObservations(filters);
      set({ observations: data, observationsLoading: false });
    } catch (err) {
      console.error('Failed to fetch observations:', err);
      set({ observationsLoading: false });
    }
  },

  // -----------------------------------------------------------------------
  // Candidate events
  // -----------------------------------------------------------------------
  events: [],
  eventsLoading: false,
  fetchEvents: async (filters = {}) => {
    set({ eventsLoading: true });
    try {
      const data = await getEvents(filters);
      set({ events: data, eventsLoading: false });
    } catch (err) {
      console.error('Failed to fetch events:', err);
      set({ eventsLoading: false });
    }
  },

  // -----------------------------------------------------------------------
  // Historical reference events
  // -----------------------------------------------------------------------
  historicalEvents: [],
  historicalLoading: false,
  fetchHistoricalEvents: async (filters = {}) => {
    set({ historicalLoading: true });
    try {
      const data = await getHistoricalEvents(filters);
      set({ historicalEvents: data, historicalLoading: false });
    } catch (err) {
      console.error('Failed to fetch historical events:', err);
      set({ historicalLoading: false });
    }
  },

  // -----------------------------------------------------------------------
  // ISS positions (filtered from observations with source_type=iss_ephemeris)
  // -----------------------------------------------------------------------
  issPositions: [],
  fetchISSPositions: async () => {
    try {
      const data = await getISSObservations({
        source_type: 'iss_ephemeris',
        limit: 200,
      });
      set({ issPositions: data });
    } catch (err) {
      console.error('Failed to fetch ISS positions:', err);
    }
  },

  // -----------------------------------------------------------------------
  // Selected event (evidence panel)
  // -----------------------------------------------------------------------
  selectedEvent: null,
  setSelectedEvent: (event) => set({ selectedEvent: event }),

  // -----------------------------------------------------------------------
  // Alert feed (flash + priority events)
  // -----------------------------------------------------------------------
  alerts: [],
  fetchAlerts: async () => {
    try {
      const data = await getEvents({
        alert_tier: 'flash',
        limit: 50,
      });
      const priority = await getEvents({
        alert_tier: 'priority',
        limit: 50,
      });
      set({ alerts: [...data, ...priority] });
    } catch (err) {
      console.error('Failed to fetch alerts:', err);
    }
  },

  // -----------------------------------------------------------------------
  // Node health
  // -----------------------------------------------------------------------
  nodes: [],
  nodesLoading: false,
  fetchNodes: async () => {
    set({ nodesLoading: true });
    try {
      const data = await getNodes();
      set({ nodes: data, nodesLoading: false });
    } catch (err) {
      console.error('Failed to fetch nodes:', err);
      set({ nodesLoading: false });
    }
  },

  // -----------------------------------------------------------------------
  // System health
  // -----------------------------------------------------------------------
  systemHealth: null,
  fetchSystemHealth: async () => {
    try {
      const data = await getHealth();
      set({ systemHealth: data });
    } catch (err) {
      console.error('Failed to fetch system health:', err);
    }
  },

  // -----------------------------------------------------------------------
  // Timeline range
  // -----------------------------------------------------------------------
  timelineRange: {
    start: new Date(Date.now() - 7 * 86_400_000), // 7 days ago
    end: new Date(),
  },
  setTimelineRange: (start, end) =>
    set({ timelineRange: { start, end } }),

  // -----------------------------------------------------------------------
  // Replay mode
  // -----------------------------------------------------------------------
  replay: {
    active: false,
    currentTime: null,
    speed: 1, // 1x, 2x, 5x, 10x
  },
  startReplay: (startTime) =>
    set({
      replay: { active: true, currentTime: startTime, speed: 1 },
    }),
  stopReplay: () =>
    set({
      replay: { active: false, currentTime: null, speed: 1 },
    }),
  setReplaySpeed: (speed) =>
    set((s) => ({
      replay: { ...s.replay, speed },
    })),
  advanceReplay: (deltaMs) =>
    set((s) => {
      if (!s.replay.active || !s.replay.currentTime) return s;
      const next = new Date(
        s.replay.currentTime.getTime() + deltaMs * s.replay.speed,
      );
      // Stop if we've reached the end of the timeline
      if (next >= s.timelineRange.end) {
        return { replay: { ...s.replay, active: false, currentTime: s.timelineRange.end } };
      }
      return { replay: { ...s.replay, currentTime: next } };
    }),

  // -----------------------------------------------------------------------
  // WebSocket connection status
  // -----------------------------------------------------------------------
  wsConnected: false,
  setWsConnected: (val) => set({ wsConnected: val }),

  // -----------------------------------------------------------------------
  // Live observation from WebSocket
  // -----------------------------------------------------------------------
  pushObservation: (obs) =>
    set((s) => ({
      observations: [obs, ...s.observations].slice(0, 5000),
    })),

  // -----------------------------------------------------------------------
  // Rules engine
  // -----------------------------------------------------------------------
  rules: [],
  fetchRules: async () => {
    try {
      const data = await getRules();
      set({ rules: data });
    } catch (err) {
      console.error('Failed to fetch rules:', err);
    }
  },

  rulesStats: null,
  fetchRulesStats: async () => {
    try {
      const data = await getRulesStats();
      set({ rulesStats: data });
    } catch (err) {
      console.error('Failed to fetch rules stats:', err);
    }
  },

  toggleRule: async (ruleId) => {
    try {
      const result = await apiToggleRule(ruleId);
      set((s) => ({
        rules: s.rules.map((r) =>
          r.rule_id === ruleId ? { ...r, enabled: result.enabled } : r,
        ),
      }));
    } catch (err) {
      console.error('Failed to toggle rule:', err);
    }
  },

  // -----------------------------------------------------------------------
  // Sweep delta
  // -----------------------------------------------------------------------
  delta: null,
  fetchDelta: async () => {
    try {
      const data = await getDelta();
      set({ delta: data });
    } catch (err) {
      console.error('Failed to fetch delta:', err);
    }
  },

  // -----------------------------------------------------------------------
  // Evaluation metrics
  // -----------------------------------------------------------------------
  latestEval: null,
  evalHistory: [],
  fetchLatestEval: async () => {
    try {
      const { getLatestEvaluation } = await import('../api/evaluation');
      const data = await getLatestEvaluation();
      set({ latestEval: data });
    } catch { /* ignore */ }
  },
  fetchEvalHistory: async () => {
    try {
      const { getEvaluationHistory } = await import('../api/evaluation');
      const data = await getEvaluationHistory();
      set({ evalHistory: data });
    } catch { /* ignore */ }
  },

  // -----------------------------------------------------------------------
  // SDR status & spectrum
  // -----------------------------------------------------------------------
  sdrStatus: null,
  sdrSpectrum: null,
  sdrRecordings: [],
  fetchSDRStatus: async () => {
    try {
      const { getSDRStatus } = await import('../api/sdr');
      const data = await getSDRStatus();
      set({ sdrStatus: data });
    } catch { /* ignore */ }
  },
  fetchSDRSpectrum: async () => {
    try {
      const { getSDRSpectrum } = await import('../api/sdr');
      const data = await getSDRSpectrum();
      set({ sdrSpectrum: data });
    } catch { /* ignore */ }
  },
  fetchSDRRecordings: async () => {
    try {
      const { getSDRRecordings } = await import('../api/sdr');
      const data = await getSDRRecordings();
      set({ sdrRecordings: data });
    } catch { /* ignore */ }
  },

  // -----------------------------------------------------------------------
  // Active filters (consumed by all data-fetching hooks)
  // -----------------------------------------------------------------------
  activeFilters: {
    sourceTypes: [],
    alertTiers: [],
    confidenceMin: 0,
    confidenceMax: 1,
    timeStart: null,
    timeEnd: null,
    bbox: null,
    status: [],
    eventType: '',
    domains: [],
  },
  setFilter: (key, value) =>
    set((s) => ({
      activeFilters: { ...s.activeFilters, [key]: value },
    })),
  setFilters: (patch) =>
    set((s) => ({
      activeFilters: { ...s.activeFilters, ...patch },
    })),
  clearFilters: () =>
    set({
      activeFilters: {
        sourceTypes: [], alertTiers: [], confidenceMin: 0, confidenceMax: 1,
        timeStart: null, timeEnd: null, bbox: null, status: [], eventType: '', domains: [],
      },
    }),

  // -----------------------------------------------------------------------
  // System clock (UTC) — updated by App component every second
  // -----------------------------------------------------------------------
  utcTime: new Date(),
  tickClock: () => set({ utcTime: new Date() }),
}));

export default useStore;
