/**
 * Search API client.
 */

import { fetchJSON } from './client';

/**
 * Global search across events, observations, and historical data.
 * @param {string} query - Search text (min 2 chars)
 * @param {string} [types] - Comma-separated: events,observations,historical
 * @param {number} [limit=20]
 */
export function globalSearch(query, types, limit = 20) {
  return fetchJSON('/search/', { q: query, types, limit });
}
