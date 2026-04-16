/**
 * MeasureTools — floating map toolbar for measurement and annotation.
 *
 * Tools:
 *   1. Distance: click-waypoint-doubleclick polyline with segment + total labels
 *   2. Area: click-polygon-doubleclick with area label
 *   3. Radius: click center + drag to set radius, filters observations within
 *   4. Clear: removes all measurement graphics
 *
 * Renders measurement geometry as MapLibre GeoJSON sources + layers.
 * All calculations use Haversine/spherical formulas from mapMeasure.js.
 */

import { useState, useEffect, useRef, useCallback } from 'react';
import { Ruler, Pentagon, Circle, Trash2 } from 'lucide-react';
import clsx from 'clsx';
import {
  haversine,
  pathDistance,
  segmentDistances,
  polygonArea,
  circleCoords,
  formatDistance,
  formatArea,
} from './mapMeasure';
import './measure-tools.css';

const MEASURE_SOURCE = 'measure-geometry';
const MEASURE_LABELS = 'measure-labels';

export default function MeasureTools({ mapRef }) {
  const [activeTool, setActiveTool] = useState(null); // 'distance' | 'area' | 'radius' | null
  const pointsRef = useRef([]);
  const dragStartRef = useRef(null);

  // ------------------------------------------------------------------
  // Ensure map sources exist
  // ------------------------------------------------------------------
  useEffect(() => {
    const map = mapRef?.current;
    if (!map || !map.isStyleLoaded()) return;

    if (!map.getSource(MEASURE_SOURCE)) {
      map.addSource(MEASURE_SOURCE, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      // Measurement lines and polygons
      map.addLayer({
        id: 'measure-line',
        type: 'line',
        source: MEASURE_SOURCE,
        filter: ['==', '$type', 'LineString'],
        paint: {
          'line-color': '#06b6d4',
          'line-width': 2,
          'line-dasharray': [4, 3],
        },
      });
      map.addLayer({
        id: 'measure-fill',
        type: 'fill',
        source: MEASURE_SOURCE,
        filter: ['==', '$type', 'Polygon'],
        paint: {
          'fill-color': '#06b6d4',
          'fill-opacity': 0.1,
        },
      });
      map.addLayer({
        id: 'measure-fill-outline',
        type: 'line',
        source: MEASURE_SOURCE,
        filter: ['==', '$type', 'Polygon'],
        paint: {
          'line-color': '#06b6d4',
          'line-width': 2,
        },
      });
      map.addLayer({
        id: 'measure-points',
        type: 'circle',
        source: MEASURE_SOURCE,
        filter: ['==', '$type', 'Point'],
        paint: {
          'circle-radius': 4,
          'circle-color': '#06b6d4',
          'circle-stroke-width': 2,
          'circle-stroke-color': '#0a0e17',
        },
      });
    }

    if (!map.getSource(MEASURE_LABELS)) {
      map.addSource(MEASURE_LABELS, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      map.addLayer({
        id: 'measure-label-layer',
        type: 'symbol',
        source: MEASURE_LABELS,
        layout: {
          'text-field': ['get', 'label'],
          'text-size': 12,
          'text-offset': [0, -1.2],
          'text-anchor': 'bottom',
          'text-font': ['Open Sans Regular'],
          'text-allow-overlap': true,
        },
        paint: {
          'text-color': '#06b6d4',
          'text-halo-color': '#0a0e17',
          'text-halo-width': 2,
        },
      });
    }
  }, [mapRef]);

  // ------------------------------------------------------------------
  // Update map geometry from current points
  // ------------------------------------------------------------------
  const updateGeometry = useCallback(() => {
    const map = mapRef?.current;
    if (!map) return;

    const pts = pointsRef.current;
    const features = [];
    const labels = [];

    if (activeTool === 'distance' && pts.length >= 2) {
      features.push({
        type: 'Feature',
        geometry: { type: 'LineString', coordinates: pts },
        properties: {},
      });
      // Segment labels
      const segs = segmentDistances(pts);
      for (const seg of segs) {
        labels.push({
          type: 'Feature',
          geometry: { type: 'Point', coordinates: seg.midpoint },
          properties: { label: formatDistance(seg.distance) },
        });
      }
      // Total label at last point
      const total = pathDistance(pts);
      labels.push({
        type: 'Feature',
        geometry: { type: 'Point', coordinates: pts[pts.length - 1] },
        properties: { label: `Total: ${formatDistance(total)}` },
      });
    }

    if (activeTool === 'area' && pts.length >= 3) {
      const ring = [...pts, pts[0]];
      features.push({
        type: 'Feature',
        geometry: { type: 'Polygon', coordinates: [ring] },
        properties: {},
      });
      const area = polygonArea(pts);
      // Label at centroid
      const cx = pts.reduce((s, p) => s + p[0], 0) / pts.length;
      const cy = pts.reduce((s, p) => s + p[1], 0) / pts.length;
      labels.push({
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [cx, cy] },
        properties: { label: formatArea(area) },
      });
    }

    if (activeTool === 'radius' && pts.length >= 1 && dragStartRef.current) {
      const center = pts[0];
      const edge = dragStartRef.current;
      const radius = haversine(center[1], center[0], edge[1], edge[0]);
      const ring = circleCoords(center, radius);
      features.push({
        type: 'Feature',
        geometry: { type: 'Polygon', coordinates: [ring] },
        properties: {},
      });
      labels.push({
        type: 'Feature',
        geometry: { type: 'Point', coordinates: center },
        properties: { label: `r = ${formatDistance(radius)}` },
      });
    }

    // Point markers
    for (const pt of pts) {
      features.push({
        type: 'Feature',
        geometry: { type: 'Point', coordinates: pt },
        properties: {},
      });
    }

    const src = map.getSource(MEASURE_SOURCE);
    if (src) src.setData({ type: 'FeatureCollection', features });
    const lsrc = map.getSource(MEASURE_LABELS);
    if (lsrc) lsrc.setData({ type: 'FeatureCollection', features: labels });
  }, [activeTool, mapRef]);

  // ------------------------------------------------------------------
  // Map click handler
  // ------------------------------------------------------------------
  useEffect(() => {
    const map = mapRef?.current;
    if (!map || !activeTool) return;

    const onClick = (e) => {
      const coord = [e.lngLat.lng, e.lngLat.lat];
      pointsRef.current.push(coord);
      updateGeometry();
    };

    const onDblClick = (e) => {
      e.preventDefault();
      // Finish measurement
      setActiveTool(null);
    };

    const onMouseMove = (e) => {
      if (activeTool === 'radius' && pointsRef.current.length === 1) {
        dragStartRef.current = [e.lngLat.lng, e.lngLat.lat];
        updateGeometry();
      }
    };

    map.on('click', onClick);
    map.on('dblclick', onDblClick);
    if (activeTool === 'radius') {
      map.on('mousemove', onMouseMove);
    }

    // Change cursor
    map.getCanvas().style.cursor = 'crosshair';

    return () => {
      map.off('click', onClick);
      map.off('dblclick', onDblClick);
      map.off('mousemove', onMouseMove);
      map.getCanvas().style.cursor = '';
    };
  }, [activeTool, mapRef, updateGeometry]);

  // ------------------------------------------------------------------
  // Tool activation
  // ------------------------------------------------------------------
  const selectTool = (tool) => {
    pointsRef.current = [];
    dragStartRef.current = null;
    if (activeTool === tool) {
      setActiveTool(null);
    } else {
      setActiveTool(tool);
    }
  };

  const clearAll = () => {
    pointsRef.current = [];
    dragStartRef.current = null;
    setActiveTool(null);
    const map = mapRef?.current;
    if (map) {
      const src = map.getSource(MEASURE_SOURCE);
      if (src) src.setData({ type: 'FeatureCollection', features: [] });
      const lsrc = map.getSource(MEASURE_LABELS);
      if (lsrc) lsrc.setData({ type: 'FeatureCollection', features: [] });
    }
  };

  return (
    <div className="measure-toolbar">
      <button
        className={clsx('measure-toolbar__btn', activeTool === 'distance' && 'measure-toolbar__btn--active')}
        onClick={() => selectTool('distance')}
        title="Measure distance (click waypoints, double-click to finish)"
      >
        <Ruler size={16} />
      </button>
      <button
        className={clsx('measure-toolbar__btn', activeTool === 'area' && 'measure-toolbar__btn--active')}
        onClick={() => selectTool('area')}
        title="Measure area (click polygon vertices, double-click to close)"
      >
        <Pentagon size={16} />
      </button>
      <button
        className={clsx('measure-toolbar__btn', activeTool === 'radius' && 'measure-toolbar__btn--active')}
        onClick={() => selectTool('radius')}
        title="Radius circle (click center, move to set radius)"
      >
        <Circle size={16} />
      </button>

      <div className="measure-toolbar__divider" />

      <button
        className="measure-toolbar__btn"
        onClick={clearAll}
        title="Clear measurements"
      >
        <Trash2 size={16} />
      </button>

      {activeTool && (
        <div className="measure-toolbar__hint">
          {activeTool === 'distance' && 'Click to add waypoints. Double-click to finish.'}
          {activeTool === 'area' && 'Click to add vertices. Double-click to close polygon.'}
          {activeTool === 'radius' && 'Click center point, then move to set radius.'}
        </div>
      )}
    </div>
  );
}
