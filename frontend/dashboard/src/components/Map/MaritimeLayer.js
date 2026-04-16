/**
 * MaritimeLayer — AIS vessel route trails and position markers on MapLibre GL.
 *
 * Two layer types:
 * - Route trails (LineString): colored by ship category
 * - Vessel markers (Symbol): ship icon rotated by heading, colored by type
 *
 * Ship categories: cargo (blue), tanker (green), military (red),
 * fishing (yellow), passenger (purple), other (gray).
 */

import maplibregl from 'maplibre-gl';

const SOURCE_ID = 'maritime-tracks';
const EMPTY_FC = { type: 'FeatureCollection', features: [] };

// Ship SVG icon (simplified ship shape pointing up)
const VESSEL_SVG = `<svg width="20" height="20" viewBox="0 0 20 20" xmlns="http://www.w3.org/2000/svg">
  <path d="M10 2 L14 14 L10 12 L6 14 Z" fill="white" stroke="rgba(0,0,0,0.5)" stroke-width="0.5"/>
</svg>`;

// Category → color mapping
const CATEGORY_COLORS = {
  cargo: '#3b82f6',
  tanker: '#22c55e',
  passenger: '#a855f7',
  fishing: '#eab308',
  military: '#ef4444',
  tug: '#f97316',
  sailing: '#06b6d4',
  pleasure: '#06b6d4',
  other: '#64748b',
};

/**
 * Initialize maritime sources and layers.
 */
export function initMaritimeLayer(map) {
  map.addSource(SOURCE_ID, {
    type: 'geojson',
    data: EMPTY_FC,
  });

  // Route trail lines
  map.addLayer({
    id: 'maritime-route-lines',
    type: 'line',
    source: SOURCE_ID,
    filter: ['==', ['get', 'feature_type'], 'route'],
    paint: {
      'line-color': categoryColorExpr(),
      'line-width': 1.5,
      'line-opacity': 0.4,
      'line-dasharray': [4, 3],
    },
    layout: {
      'line-cap': 'round',
    },
  });

  // Vessel position markers
  map.addLayer({
    id: 'maritime-vessels',
    type: 'symbol',
    source: SOURCE_ID,
    filter: ['==', ['get', 'feature_type'], 'vessel'],
    layout: {
      'icon-image': 'vessel-icon',
      'icon-size': 0.6,
      'icon-rotate': ['get', 'heading_deg'],
      'icon-rotation-alignment': 'map',
      'icon-allow-overlap': true,
      'icon-ignore-placement': true,
      'text-field': ['step', ['zoom'], '', 10, ['get', 'ship_name']],
      'text-font': ['Open Sans Regular'],
      'text-size': 9,
      'text-offset': [0, 1.4],
      'text-optional': true,
      'text-allow-overlap': false,
    },
    paint: {
      'icon-color': categoryColorExpr(),
      'icon-opacity': [
        'case',
        ['<=', ['get', 'speed_kts'], 0.5], 0.4,
        0.85,
      ],
      'text-color': 'rgba(255,255,255,0.6)',
      'text-halo-color': 'rgba(0,0,0,0.8)',
      'text-halo-width': 1,
    },
  });

  // Load vessel icon as SDF
  loadVesselIcon(map);
}

function categoryColorExpr() {
  // MapLibre match expression: ship_category → color
  return [
    'match', ['get', 'ship_category'],
    'cargo', CATEGORY_COLORS.cargo,
    'tanker', CATEGORY_COLORS.tanker,
    'passenger', CATEGORY_COLORS.passenger,
    'fishing', CATEGORY_COLORS.fishing,
    'military', CATEGORY_COLORS.military,
    'tug', CATEGORY_COLORS.tug,
    'sailing', CATEGORY_COLORS.sailing,
    'pleasure', CATEGORY_COLORS.pleasure,
    CATEGORY_COLORS.other,
  ];
}

function loadVesselIcon(map) {
  if (map.hasImage('vessel-icon')) return;
  const img = new Image(20, 20);
  img.onload = () => {
    if (!map.hasImage('vessel-icon')) {
      map.addImage('vessel-icon', img, { sdf: true });
    }
  };
  img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(VESSEL_SVG);
}

/**
 * Update vessel data from the API.
 */
export function updateMaritimeData(map, geojson) {
  const source = map.getSource(SOURCE_ID);
  if (source) source.setData(geojson || EMPTY_FC);
}

/**
 * Set up click and hover interactions for vessel markers.
 */
export function setupMaritimeInteraction(map, onVesselClick) {
  const popup = new maplibregl.Popup({
    closeButton: false,
    closeOnClick: false,
    maxWidth: '220px',
    className: 'orbital-popup',
  });

  map.on('click', 'maritime-vessels', (e) => {
    if (!e.features?.length) return;
    e.originalEvent?.stopPropagation?.();
    const props = e.features[0].properties;
    onVesselClick({
      ...props,
      _type: 'vessel',
      _coordinates: e.lngLat,
    });
  });

  map.on('mouseenter', 'maritime-vessels', (e) => {
    map.getCanvas().style.cursor = 'pointer';
    if (!e.features?.length) return;
    const p = e.features[0].properties;

    popup.setLngLat(e.lngLat).setHTML(
      `<div class="popup-content">
        <div class="popup-title">${esc(p.ship_name || p.mmsi)}</div>
        <div class="popup-row"><span>Type</span><span>${esc(p.ship_category)}</span></div>
        <div class="popup-row"><span>Speed</span><span class="popup-mono">${(p.speed_kts || 0).toFixed(1)} kts</span></div>
        <div class="popup-row"><span>Dest</span><span>${esc(p.destination || '—')}</span></div>
        ${p.flag ? `<div class="popup-row"><span>Flag</span><span>${esc(p.flag)}</span></div>` : ''}
      </div>`,
    ).addTo(map);
  });

  map.on('mouseleave', 'maritime-vessels', () => {
    map.getCanvas().style.cursor = '';
    popup.remove();
  });
}

/**
 * Toggle maritime layer visibility.
 */
export function setMaritimeLayerVisibility(map, visible) {
  const vis = visible ? 'visible' : 'none';
  for (const id of ['maritime-route-lines', 'maritime-vessels']) {
    if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', vis);
  }
}

function esc(str) {
  if (!str) return '';
  return String(str).replace(/[<>&"']/g, (c) =>
    ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&#39;' })[c],
  );
}
