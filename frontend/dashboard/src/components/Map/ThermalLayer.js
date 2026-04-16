/**
 * ThermalLayer — enhanced FIRMS thermal detection visualization.
 *
 * Four layers with LOD (level-of-detail):
 * - Heatmap (zoom 0-9): continuous FRP-weighted intensity, warm color ramp
 * - Cluster circles (zoom 6+): aggregated total/max FRP with color + size
 * - Cluster count labels (zoom 6+): feature count in cluster
 * - Individual detections (zoom 8+): per-fire circles sized by FRP
 *
 * Uses clustered GeoJSON source with aggregated FRP properties for
 * meaningful cluster visualization (total energy, max intensity).
 */

import maplibregl from 'maplibre-gl';

const SOURCE_ID = 'thermal-data';
const EMPTY_FC = { type: 'FeatureCollection', features: [] };

/**
 * Initialize thermal detection sources and layers.
 */
export function initThermalLayer(map) {
  // Clustered source with FRP aggregation
  map.addSource(SOURCE_ID, {
    type: 'geojson',
    data: EMPTY_FC,
    cluster: true,
    clusterMaxZoom: 10,
    clusterRadius: 30,
    clusterProperties: {
      // Sum of fire radiative power across cluster
      total_frp: ['+', ['coalesce', ['get', 'frp'], 10]],
      // Maximum FRP in cluster (for color grading)
      max_frp: ['max', ['coalesce', ['get', 'frp'], 10]],
      // Count of detections
      count: ['+', 1],
    },
  });

  // ---- Layer 1: Heatmap (overview zoom) ----
  map.addLayer({
    id: 'thermal-heatmap',
    type: 'heatmap',
    source: SOURCE_ID,
    maxzoom: 9,
    paint: {
      // Weight by FRP — stronger fires contribute more
      'heatmap-weight': [
        'interpolate', ['linear'],
        ['coalesce', ['get', 'frp'], 10],
        0, 0.05,
        50, 0.2,
        100, 0.4,
        500, 0.7,
        1000, 1.0,
      ],
      // Intensity increases with zoom
      'heatmap-intensity': [
        'interpolate', ['linear'], ['zoom'],
        0, 0.3,
        5, 0.6,
        9, 1.0,
      ],
      // Warm color ramp: transparent → pale yellow → orange → red → dark red
      'heatmap-color': [
        'interpolate', ['linear'], ['heatmap-density'],
        0, 'rgba(0, 0, 0, 0)',
        0.05, 'rgba(255, 255, 200, 0.1)',
        0.15, 'rgba(255, 230, 100, 0.25)',
        0.3, 'rgba(255, 200, 0, 0.4)',
        0.5, 'rgba(255, 140, 0, 0.6)',
        0.7, 'rgba(255, 69, 0, 0.75)',
        0.85, 'rgba(220, 38, 38, 0.85)',
        1.0, 'rgba(180, 0, 0, 0.95)',
      ],
      // Radius increases with zoom for continuous coverage
      'heatmap-radius': [
        'interpolate', ['linear'], ['zoom'],
        0, 8,
        4, 15,
        9, 35,
      ],
      // Fade out as individual markers appear
      'heatmap-opacity': [
        'interpolate', ['linear'], ['zoom'],
        7, 0.8,
        9, 0.3,
      ],
    },
  });

  // ---- Layer 2: Cluster circles (mid zoom) ----
  map.addLayer({
    id: 'thermal-clusters',
    type: 'circle',
    source: SOURCE_ID,
    filter: ['has', 'point_count'],
    minzoom: 6,
    paint: {
      // Radius by detection count
      'circle-radius': [
        'step', ['get', 'count'],
        10,   // default: <5 detections
        5, 14,
        20, 18,
        50, 24,
        100, 30,
      ],
      // Color by max FRP in cluster
      'circle-color': [
        'interpolate', ['linear'],
        ['get', 'max_frp'],
        0, '#fbbf24',     // Yellow — low FRP
        50, '#f97316',    // Orange — moderate
        200, '#ef4444',   // Red — high
        500, '#dc2626',   // Dark red — very high
        1000, '#991b1b',  // Deep red — extreme (likely explosion/military)
      ],
      'circle-opacity': 0.75,
      'circle-stroke-width': 2,
      'circle-stroke-color': 'rgba(255, 100, 0, 0.4)',
    },
  });

  // ---- Layer 3: Cluster count labels ----
  map.addLayer({
    id: 'thermal-cluster-count',
    type: 'symbol',
    source: SOURCE_ID,
    filter: ['has', 'point_count'],
    minzoom: 6,
    layout: {
      'text-field': '{point_count_abbreviated}',
      'text-font': ['Open Sans Bold'],
      'text-size': 11,
      'text-allow-overlap': true,
    },
    paint: {
      'text-color': '#ffffff',
    },
  });

  // ---- Layer 4: Individual detections (high zoom) ----
  map.addLayer({
    id: 'thermal-individual',
    type: 'circle',
    source: SOURCE_ID,
    filter: ['!', ['has', 'point_count']],
    minzoom: 8,
    paint: {
      // Radius by FRP
      'circle-radius': [
        'interpolate', ['linear'],
        ['coalesce', ['get', 'frp'], 10],
        0, 3,
        50, 5,
        100, 7,
        500, 11,
        1000, 16,
      ],
      // Color by FRP
      'circle-color': [
        'interpolate', ['linear'],
        ['coalesce', ['get', 'frp'], 10],
        0, '#fbbf24',
        50, '#f97316',
        200, '#ef4444',
        500, '#dc2626',
        1000, '#991b1b',
      ],
      'circle-opacity': 0.8,
      'circle-stroke-width': 1,
      'circle-stroke-color': 'rgba(255, 69, 0, 0.6)',
    },
  });
}

/**
 * Update thermal data from the API.
 */
export function updateThermalData(map, geojson) {
  const source = map.getSource(SOURCE_ID);
  if (source) source.setData(geojson || EMPTY_FC);
}

/**
 * Set up interactions for thermal layers.
 */
export function setupThermalInteraction(map) {
  const popup = new maplibregl.Popup({
    closeButton: false,
    closeOnClick: false,
    maxWidth: '220px',
    className: 'orbital-popup',
  });

  // Individual detection hover
  map.on('mouseenter', 'thermal-individual', (e) => {
    map.getCanvas().style.cursor = 'pointer';
    if (!e.features?.length) return;
    const p = e.features[0].properties;
    const frp = (p.frp || 0).toFixed(0);
    const brightness = p.brightness ? `${p.brightness.toFixed(0)}K` : '—';

    popup.setLngLat(e.lngLat).setHTML(
      `<div class="popup-content">
        <div class="popup-title" style="color:#f97316">Thermal Detection</div>
        <div class="popup-row"><span>FRP</span><span class="popup-mono">${frp} MW</span></div>
        <div class="popup-row"><span>Brightness</span><span class="popup-mono">${brightness}</span></div>
        <div class="popup-row"><span>Confidence</span><span>${esc(p.confidence)}</span></div>
        <div class="popup-row"><span>Day/Night</span><span>${p.daynight === 'D' ? 'Day' : 'Night'}</span></div>
      </div>`,
    ).addTo(map);
  });

  map.on('mouseleave', 'thermal-individual', () => {
    map.getCanvas().style.cursor = '';
    popup.remove();
  });

  // Cluster hover — show aggregate
  map.on('mouseenter', 'thermal-clusters', (e) => {
    map.getCanvas().style.cursor = 'pointer';
    if (!e.features?.length) return;
    const p = e.features[0].properties;

    popup.setLngLat(e.lngLat).setHTML(
      `<div class="popup-content">
        <div class="popup-title" style="color:#f97316">${p.point_count} Detections</div>
        <div class="popup-row"><span>Total FRP</span><span class="popup-mono">${Math.round(p.total_frp)} MW</span></div>
        <div class="popup-row"><span>Max FRP</span><span class="popup-mono">${Math.round(p.max_frp)} MW</span></div>
      </div>`,
    ).addTo(map);
  });

  map.on('mouseleave', 'thermal-clusters', () => {
    map.getCanvas().style.cursor = '';
    popup.remove();
  });

  // Click cluster → zoom in
  map.on('click', 'thermal-clusters', (e) => {
    const features = map.queryRenderedFeatures(e.point, { layers: ['thermal-clusters'] });
    if (!features.length) return;
    map.getSource(SOURCE_ID).getClusterExpansionZoom(
      features[0].properties.cluster_id,
      (err, zoom) => {
        if (err) return;
        map.easeTo({ center: features[0].geometry.coordinates, zoom: zoom + 0.5 });
      },
    );
  });
}

/**
 * Toggle thermal layer visibility.
 */
export function setThermalLayerVisibility(map, visible) {
  const vis = visible ? 'visible' : 'none';
  for (const id of ['thermal-heatmap', 'thermal-clusters', 'thermal-cluster-count', 'thermal-individual']) {
    if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', vis);
  }
}

function esc(str) {
  if (!str) return '';
  return String(str).replace(/[<>&"']/g, (c) =>
    ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&#39;' })[c],
  );
}
