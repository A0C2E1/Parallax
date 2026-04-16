/**
 * FlightLayer — manages ADS-B flight trail and aircraft marker layers on MapLibre GL.
 *
 * Two layer types:
 * - Trail lines (LineString): dashed cyan for civilian, solid red for military
 * - Aircraft markers (Symbol): heading-rotated arrow icon with callsign label
 *
 * Icon is rendered as SDF (Signed Distance Field) so MapLibre can color it
 * per-feature using paint properties.
 */

import maplibregl from 'maplibre-gl';

const SOURCE_ID = 'flight-trails';
const EMPTY_FC = { type: 'FeatureCollection', features: [] };

// SVG aircraft icon (arrow pointing up, rotated by heading)
const AIRCRAFT_SVG = `<svg width="24" height="24" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
  <path d="M12 2 L8 20 L12 16 L16 20 Z" fill="white" stroke="rgba(0,0,0,0.5)" stroke-width="0.5"/>
</svg>`;

/**
 * Initialize flight sources and layers on the map.
 * Call once after map.on('load').
 */
export function initFlightLayer(map) {
  // GeoJSON source for both trails and aircraft positions
  map.addSource(SOURCE_ID, {
    type: 'geojson',
    data: EMPTY_FC,
  });

  // Trail lines
  map.addLayer({
    id: 'flight-trail-lines',
    type: 'line',
    source: SOURCE_ID,
    filter: ['==', ['get', 'feature_type'], 'trail'],
    paint: {
      'line-color': [
        'case',
        ['get', 'is_military'], '#ef4444',
        '#22d3ee',
      ],
      'line-width': [
        'case',
        ['get', 'is_military'], 2,
        1.2,
      ],
      'line-opacity': 0.5,
      'line-dasharray': [3, 2],
    },
    layout: {
      'line-cap': 'round',
      'line-join': 'round',
    },
  });

  // Aircraft position markers
  map.addLayer({
    id: 'flight-aircraft',
    type: 'symbol',
    source: SOURCE_ID,
    filter: ['==', ['get', 'feature_type'], 'aircraft'],
    layout: {
      'icon-image': 'aircraft-icon',
      'icon-size': [
        'case',
        ['get', 'is_emergency'], 0.8,
        ['get', 'is_military'], 0.7,
        0.5,
      ],
      'icon-rotate': ['get', 'heading'],
      'icon-rotation-alignment': 'map',
      'icon-allow-overlap': true,
      'icon-ignore-placement': true,
      // Callsign label — only at higher zoom
      'text-field': ['step', ['zoom'], '', 8, ['get', 'callsign']],
      'text-font': ['Open Sans Regular'],
      'text-size': 10,
      'text-offset': [0, 1.5],
      'text-optional': true,
      'text-allow-overlap': false,
    },
    paint: {
      'icon-color': [
        'case',
        ['get', 'is_emergency'], '#ef4444',
        ['get', 'is_military'], '#f59e0b',
        '#22d3ee',
      ],
      'icon-opacity': [
        'case',
        ['get', 'on_ground'], 0.4,
        0.9,
      ],
      'text-color': 'rgba(255,255,255,0.7)',
      'text-halo-color': 'rgba(0,0,0,0.8)',
      'text-halo-width': 1,
    },
  });

  // Load the aircraft icon as SDF image
  loadAircraftIcon(map);
}

/**
 * Load the aircraft SVG as an SDF image for per-feature coloring.
 */
function loadAircraftIcon(map) {
  if (map.hasImage('aircraft-icon')) return;

  const img = new Image(24, 24);
  img.onload = () => {
    if (!map.hasImage('aircraft-icon')) {
      map.addImage('aircraft-icon', img, { sdf: true });
    }
  };
  img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(AIRCRAFT_SVG);
}

/**
 * Update flight data from the API.
 * @param {maplibregl.Map} map
 * @param {Object} geojson - FeatureCollection from /api/v1/flights/tracks
 */
export function updateFlightData(map, geojson) {
  const source = map.getSource(SOURCE_ID);
  if (source) {
    source.setData(geojson || EMPTY_FC);
  }
}

/**
 * Set up click and hover interactions for aircraft markers.
 * @param {maplibregl.Map} map
 * @param {Function} onAircraftClick - callback with aircraft properties
 */
export function setupFlightInteraction(map, onAircraftClick) {
  const popup = new maplibregl.Popup({
    closeButton: false,
    closeOnClick: false,
    maxWidth: '220px',
    className: 'orbital-popup',
  });

  // Click: select aircraft
  map.on('click', 'flight-aircraft', (e) => {
    if (!e.features?.length) return;
    e.originalEvent?.stopPropagation?.();

    const props = e.features[0].properties;
    onAircraftClick({
      icao24: props.icao24,
      callsign: props.callsign,
      altitude_m: props.altitude_m,
      heading: props.heading,
      speed_ms: props.speed_ms,
      squawk: props.squawk,
      on_ground: props.on_ground,
      origin_country: props.origin_country,
      is_military: props.is_military,
      is_emergency: props.is_emergency,
      trail_length: props.trail_length,
      distance_km: props.distance_km,
      _type: 'aircraft',
      _coordinates: e.lngLat,
    });
  });

  // Hover: cursor + popup
  map.on('mouseenter', 'flight-aircraft', (e) => {
    map.getCanvas().style.cursor = 'pointer';

    if (!e.features?.length) return;
    const p = e.features[0].properties;
    const altFt = Math.round((p.altitude_m || 0) * 3.281);
    const speedKts = Math.round((p.speed_ms || 0) * 1.944);
    const fl = Math.round(altFt / 100);

    let badges = '';
    if (p.is_emergency) badges += '<span style="color:#ef4444">EMERGENCY</span> ';
    if (p.is_military) badges += '<span style="color:#f59e0b">MIL</span> ';

    popup.setLngLat(e.lngLat).setHTML(
      `<div class="popup-content">
        <div class="popup-title">${esc(p.callsign || p.icao24)}</div>
        ${badges ? `<div style="font-size:9px;margin-bottom:2px">${badges}</div>` : ''}
        <div class="popup-row"><span>FL</span><span class="popup-mono">${fl}</span></div>
        <div class="popup-row"><span>Speed</span><span class="popup-mono">${speedKts} kts</span></div>
        <div class="popup-row"><span>Hdg</span><span class="popup-mono">${Math.round(p.heading || 0)}&deg;</span></div>
        <div class="popup-row"><span>Country</span><span>${esc(p.origin_country)}</span></div>
      </div>`,
    ).addTo(map);
  });

  map.on('mouseleave', 'flight-aircraft', () => {
    map.getCanvas().style.cursor = '';
    popup.remove();
  });
}

/**
 * Toggle flight layer visibility.
 */
export function setFlightLayerVisibility(map, visible) {
  const vis = visible ? 'visible' : 'none';
  for (const id of ['flight-trail-lines', 'flight-aircraft']) {
    if (map.getLayer(id)) {
      map.setLayoutProperty(id, 'visibility', vis);
    }
  }
}

function esc(str) {
  if (!str) return '';
  return String(str).replace(/[<>&"']/g, (c) =>
    ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&#39;' })[c],
  );
}
