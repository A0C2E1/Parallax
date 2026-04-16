/**
 * MapLibre GL layer style definitions.
 *
 * Colours are hardcoded hex because MapLibre can't read CSS custom properties.
 * Values mirror the design tokens in index.css.
 */

// ---------------------------------------------------------------------------
// Candidate event circles (clustered source)
// ---------------------------------------------------------------------------

export const EVENT_CIRCLE_PAINT = {
  // Colour by alert_tier
  'circle-color': [
    'match',
    ['get', 'alert_tier'],
    'flash', '#ef4444',
    'priority', '#f59e0b',
    'routine', '#3b82f6',
    '#3b82f6', // fallback
  ],
  // Radius by confidence_score: 4 → 12 px
  'circle-radius': [
    'interpolate', ['linear'],
    ['coalesce', ['get', 'confidence_score'], 0.5],
    0.0, 4,
    0.5, 7,
    1.0, 12,
  ],
  'circle-opacity': 0.8,
  'circle-stroke-width': 1,
  'circle-stroke-color': '#0a0e17',
};

export const EVENT_CIRCLE_LAYOUT = {
  visibility: 'visible',
};

// ---------------------------------------------------------------------------
// Cluster circles (aggregated events)
// ---------------------------------------------------------------------------

export const CLUSTER_CIRCLE_PAINT = {
  'circle-color': [
    'step',
    ['get', 'point_count'],
    '#3b82f6',   // < 10
    10, '#f59e0b', // 10–49
    50, '#ef4444', // ≥ 50
  ],
  'circle-radius': [
    'step',
    ['get', 'point_count'],
    16,   // < 10
    10, 22,
    50, 30,
  ],
  'circle-opacity': 0.75,
  'circle-stroke-width': 2,
  'circle-stroke-color': '#0a0e17',
};

export const CLUSTER_COUNT_LAYOUT = {
  'text-field': '{point_count_abbreviated}',
  'text-size': 11,
  'text-font': ['Open Sans Bold', 'Arial Unicode MS Bold'],
};

export const CLUSTER_COUNT_PAINT = {
  'text-color': '#e2e8f0',
};

// ---------------------------------------------------------------------------
// Historical reference event circles
// ---------------------------------------------------------------------------

export const HISTORICAL_CIRCLE_PAINT = {
  // Colour by observability_score: red → yellow → green
  'circle-color': [
    'interpolate', ['linear'],
    ['coalesce', ['get', 'observability_score'], 0],
    0.0, '#ef4444',
    0.5, '#f59e0b',
    1.0, '#22c55e',
  ],
  'circle-radius': [
    'interpolate', ['linear'],
    ['coalesce', ['get', 'observability_score'], 0],
    0.0, 3,
    1.0, 8,
  ],
  'circle-opacity': 0.7,
  'circle-stroke-width': 1,
  'circle-stroke-color': '#0a0e17',
};

export const HISTORICAL_CIRCLE_LAYOUT = {
  visibility: 'visible',
};

// ---------------------------------------------------------------------------
// ISS ground track
// ---------------------------------------------------------------------------

export const ISS_TRACK_LINE_PAINT = {
  'line-color': '#06b6d4',
  'line-width': 2,
  'line-dasharray': [4, 3],
  'line-opacity': 0.8,
};

export const ISS_TRACK_LINE_LAYOUT = {
  'line-join': 'round',
  'line-cap': 'round',
  visibility: 'visible',
};

export const ISS_POSITION_CIRCLE_PAINT = {
  'circle-color': '#06b6d4',
  'circle-radius': 8,
  'circle-opacity': 0.9,
  'circle-stroke-width': 3,
  'circle-stroke-color': 'rgba(6, 182, 212, 0.3)',
};

// ---------------------------------------------------------------------------
// Thermal anomaly (FIRMS)
// ---------------------------------------------------------------------------

export const THERMAL_HEATMAP_PAINT = {
  'heatmap-weight': [
    'interpolate', ['linear'],
    ['coalesce', ['get', 'frp'], 10],
    0, 0,
    50, 0.5,
    200, 1,
  ],
  'heatmap-intensity': [
    'interpolate', ['linear'], ['zoom'],
    0, 0.5,
    9, 2,
  ],
  'heatmap-color': [
    'interpolate', ['linear'], ['heatmap-density'],
    0, 'rgba(0,0,0,0)',
    0.2, 'rgba(239,68,68,0.3)',
    0.4, 'rgba(245,158,11,0.5)',
    0.6, 'rgba(245,158,11,0.7)',
    0.8, 'rgba(239,68,68,0.8)',
    1.0, 'rgba(255,255,255,0.9)',
  ],
  'heatmap-radius': [
    'interpolate', ['linear'], ['zoom'],
    0, 4,
    9, 20,
  ],
  'heatmap-opacity': 0.7,
};

export const THERMAL_CIRCLE_PAINT = {
  'circle-color': [
    'interpolate', ['linear'],
    ['coalesce', ['get', 'frp'], 10],
    0, '#f59e0b',
    100, '#ef4444',
    300, '#ffffff',
  ],
  'circle-radius': [
    'interpolate', ['linear'],
    ['coalesce', ['get', 'frp'], 10],
    0, 3,
    100, 6,
    300, 10,
  ],
  'circle-opacity': 0.75,
  'circle-stroke-width': 1,
  'circle-stroke-color': '#0a0e17',
};

export const THERMAL_CIRCLE_LAYOUT = {
  visibility: 'visible',
  // Show circles at higher zoom only (heatmap at lower)
};
