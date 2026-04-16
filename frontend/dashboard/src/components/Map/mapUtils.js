/**
 * Map data-transform utilities.
 *
 * Convert API response arrays into GeoJSON FeatureCollections for
 * imperative setData() calls. No React state involved — this is the
 * performance-critical path (ShadowBroker pattern).
 */

// ---------------------------------------------------------------------------
// Observations → GeoJSON
// ---------------------------------------------------------------------------

/**
 * Convert an array of ObservationRead objects into a GeoJSON FeatureCollection.
 * Observations without lat/lon are silently dropped.
 */
export function observationsToGeoJSON(observations) {
  const features = [];

  for (const obs of observations) {
    if (obs.lat == null || obs.lon == null) continue;

    features.push({
      type: 'Feature',
      geometry: {
        type: 'Point',
        coordinates: [obs.lon, obs.lat],
      },
      properties: {
        observation_id: obs.observation_id,
        source_type: obs.source_type,
        source_name: obs.source_name,
        timestamp_start: obs.timestamp_start,
        confidence_raw: obs.confidence_raw,
        sweep_id: obs.sweep_id,
        // Flatten signal_summary for popup access
        ...(obs.signal_summary || {}),
      },
    });
  }

  return { type: 'FeatureCollection', features };
}

// ---------------------------------------------------------------------------
// Candidate events → GeoJSON
// ---------------------------------------------------------------------------

/**
 * Convert CandidateEventRead objects into GeoJSON.
 */
export function eventsToGeoJSON(events) {
  const features = [];

  for (const evt of events) {
    if (evt.lat == null || evt.lon == null) continue;

    features.push({
      type: 'Feature',
      geometry: {
        type: 'Point',
        coordinates: [evt.lon, evt.lat],
      },
      properties: {
        event_id: evt.event_id,
        event_type_candidate: evt.event_type_candidate,
        alert_tier: evt.alert_tier,
        confidence_score: evt.confidence_score,
        status: evt.status,
        source_count: evt.source_count,
        domain_count: evt.domain_count,
        model_version: evt.model_version,
        explanation_summary: evt.explanation_summary,
        time_window_start: evt.time_window_start,
        time_window_end: evt.time_window_end,
        created_at: evt.created_at,
      },
    });
  }

  return { type: 'FeatureCollection', features };
}

// ---------------------------------------------------------------------------
// Historical events → GeoJSON
// ---------------------------------------------------------------------------

/**
 * Convert HistoricalReferenceEventRead objects into GeoJSON.
 * Extracts observability_score from iss_geometry for data-driven styling.
 */
export function historicalEventsToGeoJSON(events) {
  const features = [];

  for (const evt of events) {
    if (evt.lat == null || evt.lon == null) continue;

    const issGeom = evt.iss_geometry || {};

    features.push({
      type: 'Feature',
      geometry: {
        type: 'Point',
        coordinates: [evt.lon, evt.lat],
      },
      properties: {
        reference_event_id: evt.reference_event_id,
        event_label: evt.event_label,
        event_class: evt.event_class,
        target_class: evt.target_class,
        weapon_class: evt.weapon_class,
        certainty_grade: evt.certainty_grade,
        datetime: evt.datetime,
        source_provenance: evt.source_provenance,
        // ISS geometry fields for styling
        observability_score: issGeom.observability_score ?? 0,
        slant_range_km: issGeom.slant_range_km,
        elevation_angle_deg: issGeom.elevation_angle_deg,
        iss_lat: issGeom.iss_lat,
        iss_lon: issGeom.iss_lon,
      },
    });
  }

  return { type: 'FeatureCollection', features };
}

// ---------------------------------------------------------------------------
// ISS positions → track GeoJSON
// ---------------------------------------------------------------------------

/**
 * Connect ISS position observations into a LineString ground track
 * and a single Point for the latest position.
 *
 * Returns { track: FeatureCollection (LineString), position: FeatureCollection (Point) }.
 */
export function issPositionsToTrackGeoJSON(positions) {
  // Sort by timestamp ascending
  const sorted = [...positions]
    .filter((p) => p.lat != null && p.lon != null)
    .sort((a, b) => new Date(a.timestamp_start) - new Date(b.timestamp_start));

  const coords = sorted.map((p) => [p.lon, p.lat]);

  // Handle antimeridian crossing: split segments where longitude jumps > 180°
  const segments = [];
  let current = [];
  for (let i = 0; i < coords.length; i++) {
    if (current.length > 0) {
      const prevLon = current[current.length - 1][0];
      if (Math.abs(coords[i][0] - prevLon) > 180) {
        // Antimeridian crossing — start new segment
        if (current.length >= 2) segments.push(current);
        current = [];
      }
    }
    current.push(coords[i]);
  }
  if (current.length >= 2) segments.push(current);

  const trackFeatures = segments.map((seg) => ({
    type: 'Feature',
    geometry: { type: 'LineString', coordinates: seg },
    properties: {},
  }));

  const track = { type: 'FeatureCollection', features: trackFeatures };

  // Current position = last sorted position
  const latest = sorted[sorted.length - 1];
  const position = {
    type: 'FeatureCollection',
    features: latest
      ? [
          {
            type: 'Feature',
            geometry: {
              type: 'Point',
              coordinates: [latest.lon, latest.lat],
            },
            properties: {
              altitude_m: latest.altitude_m,
              timestamp: latest.timestamp_start,
              ...(latest.signal_summary || {}),
            },
          },
        ]
      : [],
  };

  return { track, position };
}

// ---------------------------------------------------------------------------
// Thermal observations → GeoJSON
// ---------------------------------------------------------------------------

/**
 * Convert FIRMS thermal observations to GeoJSON with FRP in properties.
 */
export function thermalToGeoJSON(observations) {
  const features = [];

  for (const obs of observations) {
    if (obs.lat == null || obs.lon == null) continue;

    const summary = obs.signal_summary || {};

    features.push({
      type: 'Feature',
      geometry: {
        type: 'Point',
        coordinates: [obs.lon, obs.lat],
      },
      properties: {
        observation_id: obs.observation_id,
        frp: summary.fire_radiative_power_MW ?? summary.frp ?? 10,
        brightness: summary.brightness_ti4_K,
        confidence: summary.confidence,
        daynight: summary.daynight,
        satellite: summary.satellite,
        timestamp: obs.timestamp_start,
      },
    });
  }

  return { type: 'FeatureCollection', features };
}

// ---------------------------------------------------------------------------
// Bounds
// ---------------------------------------------------------------------------

/**
 * Compute a [west, south, east, north] bounding box for a FeatureCollection.
 * Returns null if no features.
 */
export function getBoundsForFeatures(geojson) {
  const features = geojson?.features;
  if (!features || features.length === 0) return null;

  let west = Infinity;
  let south = Infinity;
  let east = -Infinity;
  let north = -Infinity;

  for (const f of features) {
    const coords = f.geometry?.coordinates;
    if (!coords) continue;

    if (f.geometry.type === 'Point') {
      const [lon, lat] = coords;
      if (lon < west) west = lon;
      if (lon > east) east = lon;
      if (lat < south) south = lat;
      if (lat > north) north = lat;
    } else if (f.geometry.type === 'LineString') {
      for (const [lon, lat] of coords) {
        if (lon < west) west = lon;
        if (lon > east) east = lon;
        if (lat < south) south = lat;
        if (lat > north) north = lat;
      }
    }
  }

  if (!isFinite(west)) return null;
  return [west, south, east, north];
}

// ---------------------------------------------------------------------------
// Debounce
// ---------------------------------------------------------------------------

/**
 * Debounce a function by `ms` milliseconds.
 * Per ShadowBroker pattern: 300 ms default for viewport-triggered data fetches.
 */
export function debounce(fn, ms = 300) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), ms);
  };
}

// ---------------------------------------------------------------------------
// Empty GeoJSON (reusable constant to avoid allocations)
// ---------------------------------------------------------------------------

export const EMPTY_FC = Object.freeze({
  type: 'FeatureCollection',
  features: [],
});
