/**
 * Flight tracking API client.
 */

import { fetchJSON } from './client';

/** Get all aircraft tracks as GeoJSON (trails + current positions). */
export function getFlightTracks() {
  return fetchJSON('/flights/tracks');
}

/** Flight tracker statistics. */
export function getFlightStats() {
  return fetchJSON('/flights/stats');
}

/** Recent flight anomalies. */
export function getFlightAnomalies(limit = 50) {
  return fetchJSON('/flights/anomalies', { limit });
}
