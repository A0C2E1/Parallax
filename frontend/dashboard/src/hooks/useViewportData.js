/**
 * useViewportData — fetch data only for the visible map viewport.
 *
 * ShadowBroker pattern: debounces viewport changes (300ms) and adjusts
 * the data limit based on zoom level. Zoomed out = fewer points (overview),
 * zoomed in = more points (detail).
 *
 * This prevents fetching 10K observations when the map is zoomed to global view
 * and ensures detail is available when zoomed into a specific region.
 */

import { useState, useEffect, useCallback, useRef } from 'react';
import { getObservationsGeoJSON } from '../api/client';

/**
 * Debounce hook — delays value updates until the caller stops changing.
 */
function useDebounce(value, delayMs) {
  const [debounced, setDebounced] = useState(value);

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);

  return debounced;
}

/**
 * Determine appropriate data limit based on zoom level.
 * Lower zoom = overview = fewer features = faster render.
 */
function limitForZoom(zoom) {
  if (zoom < 3) return 200;
  if (zoom < 5) return 500;
  if (zoom < 8) return 1000;
  if (zoom < 12) return 3000;
  return 5000;
}

/**
 * Track the map viewport and fetch data for the visible bounds.
 *
 * @param {React.MutableRefObject} mapRef - ref to the MapLibre GL map instance
 * @param {Object} options
 * @param {number} options.debounceMs - debounce delay (default 300ms)
 * @param {boolean} options.enabled - whether to fetch (default true)
 * @param {string} options.sourceTypes - comma-separated source types filter
 */
export default function useViewportData(mapRef, options = {}) {
  const {
    debounceMs = 300,
    enabled = true,
    sourceTypes = null,
  } = options;

  const [viewport, setViewport] = useState(null);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const fetchIdRef = useRef(0);

  const debouncedViewport = useDebounce(viewport, debounceMs);

  // Track viewport changes from the map
  useEffect(() => {
    const map = mapRef?.current;
    if (!map) return;

    const updateViewport = () => {
      const bounds = map.getBounds();
      setViewport({
        minLon: bounds.getWest(),
        minLat: bounds.getSouth(),
        maxLon: bounds.getEast(),
        maxLat: bounds.getNorth(),
        zoom: map.getZoom(),
      });
    };

    map.on('moveend', updateViewport);
    map.on('zoomend', updateViewport);

    // Initial viewport
    if (map.isStyleLoaded()) {
      updateViewport();
    } else {
      map.once('load', updateViewport);
    }

    return () => {
      map.off('moveend', updateViewport);
      map.off('zoomend', updateViewport);
    };
  }, [mapRef]);

  // Fetch data when debounced viewport changes
  useEffect(() => {
    if (!debouncedViewport || !enabled) return;

    const { minLon, minLat, maxLon, maxLat, zoom } = debouncedViewport;
    const limit = limitForZoom(zoom);

    // Unique fetch ID to discard stale responses
    const id = ++fetchIdRef.current;

    setLoading(true);

    const params = {
      bbox: `${minLon},${minLat},${maxLon},${maxLat}`,
      limit,
    };
    if (sourceTypes) params.source_types = sourceTypes;

    getObservationsGeoJSON(params)
      .then((geojson) => {
        if (fetchIdRef.current === id) {
          setData(geojson);
          setLoading(false);
        }
      })
      .catch(() => {
        if (fetchIdRef.current === id) {
          setLoading(false);
        }
      });
  }, [debouncedViewport, enabled, sourceTypes]);

  return { viewport: debouncedViewport, data, loading };
}

export { useDebounce, limitForZoom };
