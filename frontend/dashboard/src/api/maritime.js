/**
 * Maritime vessel tracking API client.
 */

import { fetchJSON } from './client';

/** Get all vessel tracks as GeoJSON (routes + positions). */
export function getMaritimeTracks() {
  return fetchJSON('/maritime/tracks');
}

/** Vessel tracker statistics. */
export function getMaritimeStats() {
  return fetchJSON('/maritime/stats');
}

/** Recent vessel anomalies. */
export function getMaritimeAnomalies(limit = 50) {
  return fetchJSON('/maritime/anomalies', { limit });
}
