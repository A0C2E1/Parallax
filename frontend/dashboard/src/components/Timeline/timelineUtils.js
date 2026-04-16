/**
 * Timeline data-transform and formatting utilities.
 */

// ---------------------------------------------------------------------------
// Observation density binning
// ---------------------------------------------------------------------------

/**
 * Bin observations into time buckets and return an array of
 * `{ time: Date, count: number }` suitable for an area chart.
 *
 * @param {Array}  observations  Array with `.timestamp_start` fields
 * @param {{ start: Date, end: Date }} timeRange
 * @param {number} bucketCount   Number of bins (default 200)
 */
export function computeObservationDensity(observations, timeRange, bucketCount = 200) {
  const { start, end } = timeRange;
  const span = end.getTime() - start.getTime();
  if (span <= 0) return [];

  const bucketMs = span / bucketCount;
  const buckets = Array.from({ length: bucketCount }, (_, i) => ({
    time: new Date(start.getTime() + i * bucketMs + bucketMs / 2),
    count: 0,
  }));

  for (const obs of observations) {
    const t = new Date(obs.timestamp_start).getTime();
    const idx = Math.floor((t - start.getTime()) / bucketMs);
    if (idx >= 0 && idx < bucketCount) {
      buckets[idx].count += 1;
    }
  }

  return buckets;
}

// ---------------------------------------------------------------------------
// Group by source type
// ---------------------------------------------------------------------------

/** Source rows displayed in the timeline, in render order. */
export const SOURCE_ROWS = [
  { key: 'api_acled',          label: 'ACLED',  color: '#ef4444' },
  { key: 'api_gdelt',          label: 'GDELT',  color: '#f97316' },
  { key: 'api_firms',          label: 'FIRMS',  color: '#f59e0b' },
  { key: 'iss_ephemeris',      label: 'ISS',    color: '#06b6d4' },
  { key: 'wifi_csi',           label: 'CSI',    color: '#8b5cf6' },
  { key: 'rf_flipper',         label: 'RF',     color: '#10b981' },
];

/**
 * Group observations by source_type.
 * Returns `Map<string, Array>` keyed by source_type.
 */
export function groupObservationsBySource(observations) {
  const groups = new Map();
  for (const row of SOURCE_ROWS) {
    groups.set(row.key, []);
  }

  for (const obs of observations) {
    const st = obs.source_type;
    if (groups.has(st)) {
      groups.get(st).push(obs);
    } else {
      // Unknown source → put into first available bucket or skip
      if (!groups.has('_other')) groups.set('_other', []);
      groups.get('_other').push(obs);
    }
  }

  return groups;
}

// ---------------------------------------------------------------------------
// Time label formatting
// ---------------------------------------------------------------------------

const pad = (n) => String(n).padStart(2, '0');

/**
 * Format a Date for the time axis, adapting to the current zoom level.
 *
 * @param {Date}   date
 * @param {number} spanHours  Total visible span in hours
 */
export function formatTimeLabel(date, spanHours) {
  if (spanHours <= 1) {
    // Minute-level
    return `${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())}`;
  }
  if (spanHours <= 48) {
    // Hour-level
    return `${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())} ${pad(date.getUTCHours())}:00`;
  }
  if (spanHours <= 720) {
    // Day-level
    return `${date.getUTCFullYear()}-${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())}`;
  }
  // Month-level
  const months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  return `${months[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
}
