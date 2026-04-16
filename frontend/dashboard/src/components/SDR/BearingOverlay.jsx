/**
 * BearingOverlay — MapLibre GL layer for KrakenSDR bearing lines.
 *
 * Renders on the map when the 'rf' layer is enabled:
 * - Bearing lines: dashed cyan from station position at bearing angle (~200 km)
 * - Triangulation points: pulsing circle with error radius
 *
 * Data source: GET /api/v1/sdr/bearings (polled every 5 s).
 */

import { useEffect, useRef } from 'react';
import useStore from '../../store';
import { getSDRBearings } from '../../api/sdr';

const POLL_MS = 5_000;
const BEARING_LINE_KM = 200;

export default function BearingOverlay({ mapRef }) {
  const rfEnabled = useStore((s) => s.layers.rf);
  const dataRef = useRef({ bearings: [], triangulations: [] });

  useEffect(() => {
    if (!rfEnabled) {
      clearLayers(mapRef.current);
      return;
    }

    let cancelled = false;

    async function poll() {
      try {
        const data = await getSDRBearings();
        if (cancelled) return;
        dataRef.current = data;
        updateMapLayers(mapRef.current, data);
      } catch { /* ignore */ }
    }

    poll();
    const id = setInterval(poll, POLL_MS);
    return () => { cancelled = true; clearInterval(id); };
  }, [rfEnabled, mapRef]);

  return null; // renders via imperative map updates
}

/* --------------------------------------------------------------------------
 * Map layer management
 * ----------------------------------------------------------------------- */

function updateMapLayers(map, data) {
  if (!map || !map.isStyleLoaded()) return;

  // ---- Bearing lines ----
  const lineFeatures = (data.bearings || []).map((b) => {
    const end = destPoint(b.station_lat, b.station_lon, b.bearing_deg, BEARING_LINE_KM);
    return {
      type: 'Feature',
      geometry: {
        type: 'LineString',
        coordinates: [
          [b.station_lon, b.station_lat],
          [end.lon, end.lat],
        ],
      },
      properties: {
        bearing: b.bearing_deg,
        frequency_mhz: (b.frequency_hz / 1e6).toFixed(2),
        confidence: b.confidence,
      },
    };
  });

  setGeoJSONSource(map, 'sdr-bearings', lineFeatures, () => {
    map.addLayer({
      id: 'sdr-bearings-layer',
      type: 'line',
      source: 'sdr-bearings',
      paint: {
        'line-color': '#06b6d4',
        'line-width': 1.5,
        'line-opacity': 0.7,
        'line-dasharray': [6, 4],
      },
    });
  });

  // ---- Triangulation points ----
  const triFeatures = (data.triangulations || []).map((t) => ({
    type: 'Feature',
    geometry: { type: 'Point', coordinates: [t.lon, t.lat] },
    properties: {
      error_km: t.error_km,
      confidence: t.avg_confidence,
      frequency_mhz: (t.frequency_hz / 1e6).toFixed(2),
    },
  }));

  setGeoJSONSource(map, 'sdr-triangulations', triFeatures, () => {
    // Error radius circle
    map.addLayer({
      id: 'sdr-tri-radius',
      type: 'circle',
      source: 'sdr-triangulations',
      paint: {
        'circle-radius': ['*', ['get', 'error_km'], 3], // visual scale
        'circle-color': 'rgba(6, 182, 212, 0.1)',
        'circle-stroke-width': 1,
        'circle-stroke-color': '#06b6d4',
        'circle-stroke-opacity': 0.5,
      },
    });

    // Center dot
    map.addLayer({
      id: 'sdr-tri-center',
      type: 'circle',
      source: 'sdr-triangulations',
      paint: {
        'circle-radius': 5,
        'circle-color': '#06b6d4',
        'circle-opacity': 0.9,
        'circle-stroke-width': 2,
        'circle-stroke-color': '#0a0e17',
      },
    });
  });

  // ---- Station positions ----
  const stationFeatures = (data.bearings || []).reduce((acc, b) => {
    const key = `${b.station_lat},${b.station_lon}`;
    if (!acc.seen.has(key)) {
      acc.seen.add(key);
      acc.features.push({
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [b.station_lon, b.station_lat] },
        properties: { station: true },
      });
    }
    return acc;
  }, { seen: new Set(), features: [] }).features;

  setGeoJSONSource(map, 'sdr-stations', stationFeatures, () => {
    map.addLayer({
      id: 'sdr-stations-layer',
      type: 'circle',
      source: 'sdr-stations',
      paint: {
        'circle-radius': 4,
        'circle-color': '#22c55e',
        'circle-stroke-width': 2,
        'circle-stroke-color': '#0a0e17',
      },
    });
  });
}

function clearLayers(map) {
  if (!map || !map.isStyleLoaded()) return;
  for (const id of ['sdr-bearings-layer', 'sdr-tri-radius', 'sdr-tri-center', 'sdr-stations-layer']) {
    if (map.getLayer(id)) map.removeLayer(id);
  }
  for (const id of ['sdr-bearings', 'sdr-triangulations', 'sdr-stations']) {
    if (map.getSource(id)) map.removeSource(id);
  }
}

function setGeoJSONSource(map, sourceId, features, addLayersFn) {
  const fc = { type: 'FeatureCollection', features };
  const src = map.getSource(sourceId);
  if (src) {
    src.setData(fc);
  } else {
    map.addSource(sourceId, { type: 'geojson', data: fc });
    addLayersFn();
  }
}

/* --------------------------------------------------------------------------
 * Geo helpers
 * ----------------------------------------------------------------------- */

/** Compute destination point given start, bearing (degrees), and distance (km). */
function destPoint(lat, lon, bearingDeg, distKm) {
  const R = 6371;
  const d = distKm / R;
  const brng = (bearingDeg * Math.PI) / 180;
  const lat1 = (lat * Math.PI) / 180;
  const lon1 = (lon * Math.PI) / 180;

  const lat2 = Math.asin(
    Math.sin(lat1) * Math.cos(d) + Math.cos(lat1) * Math.sin(d) * Math.cos(brng),
  );
  const lon2 = lon1 + Math.atan2(
    Math.sin(brng) * Math.sin(d) * Math.cos(lat1),
    Math.cos(d) - Math.sin(lat1) * Math.sin(lat2),
  );

  return {
    lat: (lat2 * 180) / Math.PI,
    lon: (lon2 * 180) / Math.PI,
  };
}
