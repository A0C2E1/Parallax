/**
 * API client for the Orbital SIGINT backend (FastAPI on port 8768).
 *
 * All functions return parsed JSON. Errors throw with status + body.
 * The Vite dev server proxies /api → localhost:8768 so no CORS issues.
 */

const API_BASE = '/api/v1';

// ---------------------------------------------------------------------------
// Core fetch helper
// ---------------------------------------------------------------------------

/**
 * GET JSON from the API. Query params with null/undefined values are omitted.
 */
export async function fetchJSON(path, params = {}) {
  const url = new URL(API_BASE + path, window.location.origin);
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '') {
      url.searchParams.set(k, String(v));
    }
  }

  const resp = await fetch(url);
  if (!resp.ok) {
    const body = await resp.text().catch(() => '');
    throw new Error(`API ${resp.status}: ${body}`);
  }
  return resp.json();
}

/**
 * PATCH JSON to the API.
 */
async function patchJSON(path, body) {
  const resp = await fetch(API_BASE + path, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!resp.ok) {
    const text = await resp.text().catch(() => '');
    throw new Error(`API ${resp.status}: ${text}`);
  }
  return resp.json();
}

/**
 * POST JSON to the API.
 */
export async function postJSON(path, body = {}) {
  const resp = await fetch(API_BASE + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!resp.ok) {
    const text = await resp.text().catch(() => '');
    throw new Error(`API ${resp.status}: ${text}`);
  }
  return resp.json();
}

// ---------------------------------------------------------------------------
// Observations
// ---------------------------------------------------------------------------

/**
 * @param {Object} filters
 * @param {string}  [filters.source_type]
 * @param {string}  [filters.time_start]  ISO datetime
 * @param {string}  [filters.time_end]    ISO datetime
 * @param {number}  [filters.min_lat]
 * @param {number}  [filters.max_lat]
 * @param {number}  [filters.min_lon]
 * @param {number}  [filters.max_lon]
 * @param {string}  [filters.sweep_id]
 * @param {number}  [filters.limit=200]
 * @param {number}  [filters.offset=0]
 */
export function getObservations(filters = {}) {
  return fetchJSON('/observations/', {
    limit: 200,
    offset: 0,
    ...filters,
  });
}

// ---------------------------------------------------------------------------
// Candidate events
// ---------------------------------------------------------------------------

/**
 * @param {Object} filters
 * @param {string} [filters.alert_tier]      flash | priority | routine
 * @param {string} [filters.status]          tentative | reviewed | dismissed | confirmed_historical_match
 * @param {number} [filters.confidence_min]  0.0 – 1.0
 * @param {string} [filters.time_start]
 * @param {string} [filters.time_end]
 * @param {number} [filters.limit=100]
 * @param {number} [filters.offset=0]
 */
export function getEvents(filters = {}) {
  return fetchJSON('/events/', {
    limit: 100,
    offset: 0,
    ...filters,
  });
}

/**
 * Get full event detail with evidence.
 */
export function getEventDetail(eventId) {
  return fetchJSON(`/events/${eventId}`);
}

/**
 * Update event review status.
 */
export function updateEventStatus(eventId, status) {
  return patchJSON(`/events/${eventId}/status`, { status });
}

/**
 * Add operator notes to an event.
 */
export function updateEventNotes(eventId, operatorNotes) {
  return patchJSON(`/events/${eventId}/notes`, { operator_notes: operatorNotes });
}

// ---------------------------------------------------------------------------
// Historical reference events
// ---------------------------------------------------------------------------

/**
 * @param {Object} filters
 * @param {string} [filters.event_class]
 * @param {string} [filters.time_start]
 * @param {string} [filters.time_end]
 * @param {number} [filters.min_lat]
 * @param {number} [filters.max_lat]
 * @param {number} [filters.min_lon]
 * @param {number} [filters.max_lon]
 * @param {string} [filters.source_provenance]
 * @param {number} [filters.limit=500]
 */
export function getHistoricalEvents(filters = {}) {
  return fetchJSON('/historical/', {
    limit: 500,
    offset: 0,
    ...filters,
  });
}

/**
 * Get a single historical event with ISS geometry.
 */
export function getHistoricalEventDetail(referenceEventId) {
  return fetchJSON(`/historical/${referenceEventId}`);
}

// ---------------------------------------------------------------------------
// Nodes
// ---------------------------------------------------------------------------

export function getNodes() {
  return fetchJSON('/nodes/');
}

export function getNodeDetail(nodeId) {
  return fetchJSON(`/nodes/${nodeId}`);
}

// ---------------------------------------------------------------------------
// Sweeps
// ---------------------------------------------------------------------------

export function getSweeps(limit = 20) {
  return fetchJSON('/sweeps/', { limit });
}

export function getSweepDetail(sweepId) {
  return fetchJSON(`/sweeps/${sweepId}`);
}

export function getSweepDelta(sweepId) {
  return fetchJSON(`/sweeps/${sweepId}/delta`);
}

export function triggerSweep() {
  return postJSON('/sweeps/trigger');
}

// ---------------------------------------------------------------------------
// Health
// ---------------------------------------------------------------------------

export function getHealth() {
  return fetchJSON('/health');
}

export function getDbHealth() {
  return fetchJSON('/health/db');
}

export function getRedisHealth() {
  return fetchJSON('/health/redis');
}

// ---------------------------------------------------------------------------
// GeoJSON (map-optimised endpoints — server-side geometry construction)
// ---------------------------------------------------------------------------

/**
 * @param {Object} params
 * @param {string} [params.source_types]  Comma-separated source types
 * @param {string} [params.time_start]
 * @param {string} [params.time_end]
 * @param {string} [params.bbox]          "min_lon,min_lat,max_lon,max_lat"
 * @param {number} [params.limit=2000]
 */
export function getObservationsGeoJSON(params = {}) {
  return fetchJSON('/geojson/observations', { limit: 2000, ...params });
}

export function getEventsGeoJSON(params = {}) {
  return fetchJSON('/geojson/events', { limit: 500, ...params });
}

export function getHistoricalGeoJSON(params = {}) {
  return fetchJSON('/geojson/historical', { limit: 2000, ...params });
}

export function getISSTrackGeoJSON(params = {}) {
  return fetchJSON('/geojson/iss-track', params);
}

export function getThermalHeatmapGeoJSON(params = {}) {
  return fetchJSON('/geojson/heatmap/thermal', { limit: 5000, ...params });
}

// ---------------------------------------------------------------------------
// Rules engine
// ---------------------------------------------------------------------------

export function getRules() {
  return fetchJSON('/rules/');
}

export function getRulesStats() {
  return fetchJSON('/rules/stats');
}

export function getDelta() {
  return fetchJSON('/rules/delta/latest');
}

export function toggleRule(ruleId) {
  return postJSON(`/rules/${ruleId}/toggle`);
}

// ---------------------------------------------------------------------------
// Model registry
// ---------------------------------------------------------------------------

export function getModels() {
  return fetchJSON('/models/');
}

export function getActiveModels() {
  return fetchJSON('/models/active');
}

export function getModelDetail(modelId) {
  return fetchJSON(`/models/${modelId}`);
}

export function getInferenceHealth() {
  return fetchJSON('/models/inference/health');
}

export function deployModel(modelId) {
  return postJSON(`/models/${modelId}/deploy`);
}

export function retireModel(modelId) {
  return postJSON(`/models/${modelId}/retire`);
}
