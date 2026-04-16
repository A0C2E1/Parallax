/**
 * JammingLayer — GPS jamming zone heatmap and circle visualization.
 *
 * Three layers:
 * - Heatmap (low zoom): continuous intensity visualization, yellow→red
 * - Circles (high zoom): individual zones with radius by severity
 * - Labels (high zoom): degradation percentage text
 *
 * Data: GeoJSON Points with degradation_ratio property (0-1).
 */

import maplibregl from 'maplibre-gl';

const SOURCE_ID = 'jamming-zones';
const EMPTY_FC = { type: 'FeatureCollection', features: [] };

/**
 * Initialize jamming zone sources and layers.
 */
export function initJammingLayer(map) {
  map.addSource(SOURCE_ID, {
    type: 'geojson',
    data: EMPTY_FC,
  });

  // Heatmap layer — continuous intensity (low-medium zoom)
  map.addLayer({
    id: 'jamming-heatmap',
    type: 'heatmap',
    source: SOURCE_ID,
    maxzoom: 12,
    paint: {
      // Weight by degradation ratio (higher = more intense jamming)
      'heatmap-weight': [
        'interpolate', ['linear'],
        ['coalesce', ['get', 'degradation_ratio'], 0.5],
        0, 0,
        1, 1,
      ],
      // Increase intensity at higher zoom
      'heatmap-intensity': [
        'interpolate', ['linear'], ['zoom'],
        0, 0.5,
        8, 1.5,
        12, 2,
      ],
      // Color ramp: transparent → yellow → orange → red
      'heatmap-color': [
        'interpolate', ['linear'], ['heatmap-density'],
        0, 'rgba(0, 0, 0, 0)',
        0.1, 'rgba(255, 255, 0, 0.15)',
        0.25, 'rgba(255, 255, 0, 0.3)',
        0.4, 'rgba(255, 165, 0, 0.5)',
        0.6, 'rgba(255, 69, 0, 0.65)',
        0.8, 'rgba(239, 68, 68, 0.8)',
        1, 'rgba(200, 0, 0, 0.9)',
      ],
      // Radius increases with zoom
      'heatmap-radius': [
        'interpolate', ['linear'], ['zoom'],
        0, 15,
        6, 25,
        12, 40,
      ],
      'heatmap-opacity': [
        'interpolate', ['linear'], ['zoom'],
        8, 0.7,
        12, 0.3,
      ],
    },
  });

  // Circle layer — individual zones (high zoom)
  map.addLayer({
    id: 'jamming-circles',
    type: 'circle',
    source: SOURCE_ID,
    minzoom: 8,
    paint: {
      'circle-radius': [
        'interpolate', ['linear'],
        ['coalesce', ['get', 'degradation_ratio'], 0.5],
        0.1, 8,
        0.3, 12,
        0.5, 18,
        0.8, 28,
      ],
      'circle-color': [
        'interpolate', ['linear'],
        ['coalesce', ['get', 'degradation_ratio'], 0.5],
        0.1, '#fbbf24',   // Yellow — mild
        0.3, '#f59e0b',   // Amber — moderate
        0.5, '#f97316',   // Orange — significant
        0.8, '#ef4444',   // Red — severe
      ],
      'circle-opacity': [
        'interpolate', ['linear'], ['zoom'],
        8, 0.3,
        12, 0.5,
      ],
      'circle-stroke-width': 1.5,
      'circle-stroke-color': '#ef4444',
      'circle-stroke-opacity': 0.6,
    },
  });

  // Label layer — degradation percentage
  map.addLayer({
    id: 'jamming-labels',
    type: 'symbol',
    source: SOURCE_ID,
    minzoom: 9,
    layout: {
      'text-field': [
        'concat',
        ['to-string', ['round', ['*', ['coalesce', ['get', 'degradation_ratio'], 0], 100]]],
        '% jammed',
      ],
      'text-font': ['Open Sans Bold'],
      'text-size': 11,
      'text-allow-overlap': false,
    },
    paint: {
      'text-color': '#ffffff',
      'text-halo-color': 'rgba(0, 0, 0, 0.9)',
      'text-halo-width': 1.5,
    },
  });
}

/**
 * Update jamming zone data from the API.
 */
export function updateJammingData(map, geojson) {
  const source = map.getSource(SOURCE_ID);
  if (source) source.setData(geojson || EMPTY_FC);
}

/**
 * Set up hover interactions for jamming zones.
 */
export function setupJammingInteraction(map) {
  const popup = new maplibregl.Popup({
    closeButton: false,
    closeOnClick: false,
    maxWidth: '220px',
    className: 'orbital-popup',
  });

  map.on('mouseenter', 'jamming-circles', (e) => {
    map.getCanvas().style.cursor = 'pointer';
    if (!e.features?.length) return;
    const p = e.features[0].properties;
    const pct = Math.round((p.degradation_ratio || 0) * 100);
    const total = p.total_aircraft || 0;
    const degraded = p.degraded_aircraft || 0;

    popup.setLngLat(e.lngLat).setHTML(
      `<div class="popup-content">
        <div class="popup-title" style="color:#ef4444">GPS Jamming Zone</div>
        <div class="popup-row"><span>Severity</span><span class="popup-mono" style="color:${pct > 50 ? '#ef4444' : '#f59e0b'}">${pct}%</span></div>
        <div class="popup-row"><span>Aircraft</span><span class="popup-mono">${degraded}/${total} affected</span></div>
        ${p.grid_cell ? `<div class="popup-row"><span>Grid</span><span class="popup-mono">${esc(p.grid_cell)}</span></div>` : ''}
      </div>`,
    ).addTo(map);
  });

  map.on('mouseleave', 'jamming-circles', () => {
    map.getCanvas().style.cursor = '';
    popup.remove();
  });
}

/**
 * Toggle jamming layer visibility.
 */
export function setJammingLayerVisibility(map, visible) {
  const vis = visible ? 'visible' : 'none';
  for (const id of ['jamming-heatmap', 'jamming-circles', 'jamming-labels']) {
    if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', vis);
  }
}

function esc(str) {
  if (!str) return '';
  return String(str).replace(/[<>&"']/g, (c) =>
    ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&#39;' })[c],
  );
}
