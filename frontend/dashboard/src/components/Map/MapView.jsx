/**
 * MapView — primary map component using MapLibre GL JS.
 *
 * Fetches pre-formatted GeoJSON from /api/v1/geojson/ endpoints and pushes
 * it into map sources via setData(). No React state for geo data — this is
 * the ShadowBroker pattern for 10 000+ marker performance.
 *
 * Refresh strategy:
 *   - Live layers (events + thermal): every 30 s
 *   - ISS track: every 60 s
 *   - Historical: on viewport change (debounced 300 ms)
 */

import { useEffect, useRef } from 'react';
import maplibregl from 'maplibre-gl';
import useStore from '../../store';
import useTheme from '../../hooks/useTheme';
import { getMapColors } from '../../themes/mapColors';
import {
  getEventsGeoJSON,
  getHistoricalGeoJSON,
  getISSTrackGeoJSON,
  getThermalHeatmapGeoJSON,
} from '../../api/client';
import { EMPTY_FC, debounce } from './mapUtils';
import {
  EVENT_CIRCLE_PAINT,
  EVENT_CIRCLE_LAYOUT,
  CLUSTER_CIRCLE_PAINT,
  CLUSTER_COUNT_LAYOUT,
  CLUSTER_COUNT_PAINT,
  HISTORICAL_CIRCLE_PAINT,
  HISTORICAL_CIRCLE_LAYOUT,
  ISS_TRACK_LINE_PAINT,
  ISS_TRACK_LINE_LAYOUT,
  ISS_POSITION_CIRCLE_PAINT,
  THERMAL_HEATMAP_PAINT,
  THERMAL_CIRCLE_PAINT,
  THERMAL_CIRCLE_LAYOUT,
} from './mapLayers';
import { applyLOD, simplifyForRendering, applyRenderBudget, CLUSTER_SOURCE_OPTIONS } from './mapPerformance';
import { PositionInterpolator } from './positionInterpolator';

const INTERACTIVE_LAYERS = [
  'events-layer',
  'events-cluster-layer',
  'historical-layer',
];

const LIVE_REFRESH_MS = 30_000;
const ISS_REFRESH_MS = 60_000;

// Module-level position interpolator for smooth marker animation
const flightInterpolator = new PositionInterpolator(10_000);

export default function MapView() {
  const mapContainer = useRef(null);
  const mapRef = useRef(null);
  const intervalsRef = useRef([]);
  const { mapStyle } = useTheme();

  const initialState = useStore.getState().mapState;

  // Theme change: swap MapLibre base style and re-add data layers
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    map.setStyle(mapStyle);
    map.once('style.load', () => {
      addSources(map);
      addLayers(map);
      refreshAllLayers(map);
    });
  }, [mapStyle]);

  // Listen for keyboard map commands
  useEffect(() => {
    const handler = (e) => {
      const map = mapRef.current;
      if (!map) return;
      const action = e.detail;
      if (action === 'zoomIn') map.zoomIn();
      else if (action === 'zoomOut') map.zoomOut();
      else if (action === 'goHome') map.flyTo({ center: [35.0, 33.0], zoom: 5 });
      else if (action === 'fitBounds') map.fitBounds([[25, 30], [55, 42]], { padding: 40 });
    };
    window.addEventListener('orbital:map', handler);
    return () => window.removeEventListener('orbital:map', handler);
  }, []);

  // ------------------------------------------------------------------
  // Map initialisation
  // ------------------------------------------------------------------
  useEffect(() => {
    if (mapRef.current) return;

    const map = new maplibregl.Map({
      container: mapContainer.current,
      style: mapStyle,
      center: initialState.center,
      zoom: initialState.zoom,
      bearing: initialState.bearing,
      pitch: initialState.pitch,
      maxPitch: 60,
      attributionControl: false,
    });

    map.addControl(new maplibregl.NavigationControl(), 'top-right');
    map.addControl(
      new maplibregl.ScaleControl({ maxWidth: 200, unit: 'metric' }),
      'bottom-left',
    );
    map.addControl(
      new maplibregl.AttributionControl({ compact: true }),
      'bottom-right',
    );

    map.dragRotate.disable();
    map.keyboard.disableRotation();

    map.on('load', () => {
      addSources(map);
      addLayers(map);
      bindInteractions(map);

      // Initial LOD + data load
      applyLOD(map);
      refreshAllLayers(map);

      // LOD updates on zoom
      map.on('zoom', () => applyLOD(map));

      // Periodic refresh
      intervalsRef.current.push(
        setInterval(() => refreshLiveLayers(map), LIVE_REFRESH_MS),
      );
      intervalsRef.current.push(
        setInterval(() => refreshISSTrack(map), ISS_REFRESH_MS),
      );
    });

    // Viewport change → debounced refetch + store sync
    const onMoveEnd = debounce(() => {
      const c = map.getCenter();
      useStore.getState().setMapState({
        center: [c.lng, c.lat],
        zoom: map.getZoom(),
        bearing: map.getBearing(),
        pitch: map.getPitch(),
      });
      refreshAllLayers(map);
    }, 300);
    map.on('moveend', onMoveEnd);

    mapRef.current = map;

    return () => {
      intervalsRef.current.forEach(clearInterval);
      intervalsRef.current = [];
      map.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ------------------------------------------------------------------
  // Layer visibility sync
  // ------------------------------------------------------------------
  useEffect(() => {
    const unsub = useStore.subscribe(
      (state) => state.layers,
      (layers) => {
        const map = mapRef.current;
        if (!map || !map.isStyleLoaded()) return;

        const mapping = {
          conflict: ['events-layer', 'events-cluster-layer', 'events-cluster-count'],
          historical: ['historical-layer'],
          orbital: ['iss-track-layer', 'iss-position-layer'],
          thermal: ['thermal-heatmap-layer', 'thermal-circle-layer'],
        };

        for (const [key, layerIds] of Object.entries(mapping)) {
          const vis = layers[key] ? 'visible' : 'none';
          for (const id of layerIds) {
            if (map.getLayer(id)) {
              map.setLayoutProperty(id, 'visibility', vis);
            }
          }
        }
      },
    );
    return unsub;
  }, []);

  return <div ref={mapContainer} className="map-container" />;
}

// ======================================================================
// Data fetching — GeoJSON endpoints → map sources
// ======================================================================

async function refreshAllLayers(map) {
  await Promise.all([
    refreshLiveLayers(map),
    refreshISSTrack(map),
    refreshHistorical(map),
  ]);
}

async function refreshLiveLayers(map) {
  if (!map || !map.isStyleLoaded()) return;

  try {
    const [eventsGJ, thermalGJ] = await Promise.all([
      getEventsGeoJSON(),
      getThermalHeatmapGeoJSON(),
    ]);

    // Apply render budget across sources
    const budgeted = applyRenderBudget({
      events: eventsGJ,
      thermal: thermalGJ,
    });

    // Simplify for rendering (strip heavy properties if >3000 features)
    const simplifiedEvents = simplifyForRendering(budgeted.events);

    // Update positions for smooth interpolation (flight/maritime data)
    if (simplifiedEvents?.features) {
      flightInterpolator.update(simplifiedEvents.features);
    }

    const evSrc = map.getSource('events-source');
    if (evSrc) evSrc.setData(simplifiedEvents);

    const thSrc = map.getSource('thermal-source');
    if (thSrc) thSrc.setData(budgeted.thermal);
  } catch (err) {
    console.warn('Failed to refresh live layers:', err.message);
  }
}

async function refreshISSTrack(map) {
  if (!map || !map.isStyleLoaded()) return;

  try {
    const gj = await getISSTrackGeoJSON();

    const trackFeatures = gj.features.filter((f) => f.properties?.layer === 'track');
    const posFeatures = gj.features.filter((f) => f.properties?.layer === 'position');

    const trackSrc = map.getSource('iss-track-source');
    if (trackSrc) trackSrc.setData({ type: 'FeatureCollection', features: trackFeatures });

    const posSrc = map.getSource('iss-position-source');
    if (posSrc) posSrc.setData({ type: 'FeatureCollection', features: posFeatures });
  } catch (err) {
    console.warn('Failed to refresh ISS track:', err.message);
  }
}

async function refreshHistorical(map) {
  if (!map || !map.isStyleLoaded()) return;

  try {
    const gj = await getHistoricalGeoJSON();
    const src = map.getSource('historical-source');
    if (src) src.setData(gj);
  } catch (err) {
    console.warn('Failed to refresh historical layer:', err.message);
  }
}

// ======================================================================
// Map setup
// ======================================================================

function addSources(map) {
  // Events source with cluster property aggregation for enhanced cluster display
  map.addSource('events-source', {
    type: 'geojson',
    data: EMPTY_FC,
    ...CLUSTER_SOURCE_OPTIONS,
  });
  map.addSource('historical-source', { type: 'geojson', data: EMPTY_FC });
  map.addSource('iss-track-source', { type: 'geojson', data: EMPTY_FC });
  map.addSource('iss-position-source', { type: 'geojson', data: EMPTY_FC });
  map.addSource('thermal-source', { type: 'geojson', data: EMPTY_FC });
}

function addLayers(map) {
  map.addLayer({ id: 'thermal-heatmap-layer', type: 'heatmap', source: 'thermal-source', maxzoom: 12, paint: THERMAL_HEATMAP_PAINT });
  map.addLayer({ id: 'thermal-circle-layer', type: 'circle', source: 'thermal-source', minzoom: 8, paint: THERMAL_CIRCLE_PAINT, layout: THERMAL_CIRCLE_LAYOUT });
  map.addLayer({ id: 'historical-layer', type: 'circle', source: 'historical-source', paint: HISTORICAL_CIRCLE_PAINT, layout: HISTORICAL_CIRCLE_LAYOUT });
  map.addLayer({ id: 'iss-track-layer', type: 'line', source: 'iss-track-source', paint: ISS_TRACK_LINE_PAINT, layout: ISS_TRACK_LINE_LAYOUT });
  map.addLayer({ id: 'iss-position-layer', type: 'circle', source: 'iss-position-source', paint: ISS_POSITION_CIRCLE_PAINT });
  map.addLayer({ id: 'events-cluster-layer', type: 'circle', source: 'events-source', filter: ['has', 'point_count'], paint: CLUSTER_CIRCLE_PAINT });
  map.addLayer({ id: 'events-cluster-count', type: 'symbol', source: 'events-source', filter: ['has', 'point_count'], layout: CLUSTER_COUNT_LAYOUT, paint: CLUSTER_COUNT_PAINT });
  map.addLayer({ id: 'events-layer', type: 'circle', source: 'events-source', filter: ['!', ['has', 'point_count']], paint: EVENT_CIRCLE_PAINT, layout: EVENT_CIRCLE_LAYOUT });
}

function bindInteractions(map) {
  const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, maxWidth: '280px', className: 'orbital-popup' });

  for (const layerId of INTERACTIVE_LAYERS) {
    map.on('mouseenter', layerId, () => { map.getCanvas().style.cursor = 'pointer'; });
    map.on('mouseleave', layerId, () => { map.getCanvas().style.cursor = ''; popup.remove(); });
  }

  map.on('mousemove', 'events-layer', (e) => {
    if (!e.features?.length) return;
    const p = e.features[0].properties;
    popup.setLngLat(e.lngLat).setHTML(
      `<div class="popup-content">
        <div class="popup-title">${esc(p.event_type_candidate)}</div>
        <div class="popup-row"><span>Confidence</span><span class="popup-mono">${fmt(p.confidence_score)}</span></div>
        <div class="popup-row"><span>Tier</span><span class="popup-badge popup-badge--${p.alert_tier}">${(p.alert_tier || '').toUpperCase()}</span></div>
        <div class="popup-row"><span>Time</span><span class="popup-mono">${fmtTime(p.time_window_start)}</span></div>
      </div>`,
    ).addTo(map);
  });

  map.on('mousemove', 'historical-layer', (e) => {
    if (!e.features?.length) return;
    const p = e.features[0].properties;
    popup.setLngLat(e.lngLat).setHTML(
      `<div class="popup-content">
        <div class="popup-title">${esc(p.event_class)} — ${esc(p.weapon_class || '')}</div>
        <div class="popup-row"><span>Observability</span><span class="popup-mono">${fmt(p.observability_score)}</span></div>
        <div class="popup-row"><span>Date</span><span class="popup-mono">${fmtTime(p.datetime)}</span></div>
        <div class="popup-row"><span>Grade</span><span>${esc(p.certainty_grade)}</span></div>
      </div>`,
    ).addTo(map);
  });

  map.on('click', 'events-layer', (e) => {
    if (!e.features?.length) return;
    e.originalEvent.stopPropagation?.();
    useStore.getState().setSelectedEvent({ ...e.features[0].properties, _type: 'event', _coordinates: e.lngLat });
  });

  map.on('click', 'historical-layer', (e) => {
    if (!e.features?.length) return;
    e.originalEvent.stopPropagation?.();
    useStore.getState().setSelectedEvent({ ...e.features[0].properties, _type: 'historical', _coordinates: e.lngLat });
  });

  map.on('click', 'events-cluster-layer', (e) => {
    const features = map.queryRenderedFeatures(e.point, { layers: ['events-cluster-layer'] });
    if (!features.length) return;
    map.getSource('events-source').getClusterExpansionZoom(features[0].properties.cluster_id, (err, zoom) => {
      if (err) return;
      map.easeTo({ center: features[0].geometry.coordinates, zoom: zoom + 0.5 });
    });
  });

  map.on('click', (e) => {
    const features = map.queryRenderedFeatures(e.point, { layers: INTERACTIVE_LAYERS });
    if (features.length === 0) useStore.getState().setSelectedEvent(null);
  });
}

function esc(str) {
  if (!str) return '';
  return String(str).replace(/[<>&"']/g, (c) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&#39;' })[c]);
}
function fmt(n) { return n == null ? '—' : Number(n).toFixed(2); }
function fmtTime(ts) {
  if (!ts) return '—';
  try { return new Date(ts).toISOString().replace('T', ' ').slice(0, 19) + 'Z'; } catch { return String(ts).slice(0, 19); }
}
