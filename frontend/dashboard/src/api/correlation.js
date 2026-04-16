/**
 * Correlation & recurrence API — endpoints for pattern recurrence detection.
 *
 * All functions return parsed JSON via the shared fetchJSON helper.
 */

import { fetchJSON } from './client';

// ---------------------------------------------------------------------------
// Recurrence patterns
// ---------------------------------------------------------------------------

/**
 * Get detected recurring patterns.
 *
 * @param {Object} filters
 * @param {number} [filters.min_strength]  Minimum autocorrelation strength (0-1)
 * @param {string} [filters.region_id]     Filter by region
 * @param {number} [filters.limit=50]
 */
export function getRecurrencePatterns(filters = {}) {
  return fetchJSON('/correlation/recurrence', { limit: 50, ...filters });
}

/**
 * Get raw time-series data for a specific recurrence pattern,
 * suitable for the overlaid period chart.
 *
 * Returns: { pattern_id, period_seconds, instances: [{ period_index, points: [{ offset_seconds, event_count }] }], mean_curve: [{ offset_seconds, event_count }] }
 *
 * @param {string} patternId
 * @param {Object} [params]
 * @param {number} [params.max_periods]  Max number of period instances to return
 */
export function getRecurrenceData(patternId, params = {}) {
  return fetchJSON(`/correlation/recurrence/${patternId}/data`, params);
}
