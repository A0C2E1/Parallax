/**
 * useMapData — manages the map data lifecycle.
 *
 * Fetches GeoJSON layers based on visibility, timeline range, and replay
 * state. Auto-refreshes live layers every 30 s. Integrates with WebSocket
 * for real-time observation push.
 */

import { useEffect, useRef, useCallback } from 'react';
import useStore from '../store';
import {
  getEventsGeoJSON,
  getHistoricalGeoJSON,
  getISSTrackGeoJSON,
  getThermalHeatmapGeoJSON,
} from '../api/client';
import { EMPTY_FC } from '../components/Map/mapUtils';

const LIVE_INTERVAL_MS = 30_000;

export default function useMapData(mapRef) {
  const layers = useStore((s) => s.layers);
  const timelineRange = useStore((s) => s.timelineRange);
  const replay = useStore((s) => s.replay);
  const intervalRef = useRef(null);

  const setSource = useCallback(
    (sourceId, data) => {
      const map = mapRef.current;
      if (!map || !map.isStyleLoaded()) return;
      const src = map.getSource(sourceId);
      if (src) src.setData(data);
    },
    [mapRef],
  );

  // Build time params from timeline range
  const timeParams = useCallback(() => {
    const effective = replay.active && replay.currentTime
      ? { time_end: replay.currentTime.toISOString() }
      : {};
    return {
      time_start: timelineRange.start.toISOString(),
      time_end: timelineRange.end.toISOString(),
      ...effective,
    };
  }, [timelineRange, replay]);

  // Fetch a single layer's GeoJSON and push to the map source
  const fetchLayer = useCallback(
    async (layerKey) => {
      const tp = timeParams();

      try {
        switch (layerKey) {
          case 'conflict': {
            const gj = await getEventsGeoJSON(tp);
            setSource('events-source', gj);
            break;
          }
          case 'thermal': {
            const gj = await getThermalHeatmapGeoJSON(tp);
            setSource('thermal-source', gj);
            break;
          }
          case 'orbital': {
            const gj = await getISSTrackGeoJSON(tp);
            const tracks = gj.features.filter((f) => f.properties?.layer === 'track');
            const pos = gj.features.filter((f) => f.properties?.layer === 'position');
            setSource('iss-track-source', { type: 'FeatureCollection', features: tracks });
            setSource('iss-position-source', { type: 'FeatureCollection', features: pos });
            break;
          }
          case 'historical': {
            const gj = await getHistoricalGeoJSON(tp);
            setSource('historical-source', gj);
            break;
          }
          default:
            break;
        }
      } catch (err) {
        console.warn(`Failed to fetch ${layerKey} layer:`, err.message);
      }
    },
    [timeParams, setSource],
  );

  // Fetch all enabled layers
  const fetchAllEnabled = useCallback(async () => {
    const fetches = [];
    for (const [key, enabled] of Object.entries(layers)) {
      if (enabled) {
        fetches.push(fetchLayer(key));
      }
    }
    await Promise.allSettled(fetches);
  }, [layers, fetchLayer]);

  // Clear data for disabled layers
  const clearDisabled = useCallback(() => {
    const sourceMap = {
      conflict: ['events-source'],
      thermal: ['thermal-source'],
      orbital: ['iss-track-source', 'iss-position-source'],
      historical: ['historical-source'],
    };

    for (const [key, sourceIds] of Object.entries(sourceMap)) {
      if (!layers[key]) {
        for (const id of sourceIds) {
          setSource(id, EMPTY_FC);
        }
      }
    }
  }, [layers, setSource]);

  // Main effect: fetch on mount, on layer/timeline change
  useEffect(() => {
    clearDisabled();
    fetchAllEnabled();

    // Auto-refresh live layers
    intervalRef.current = setInterval(fetchAllEnabled, LIVE_INTERVAL_MS);

    return () => {
      if (intervalRef.current) clearInterval(intervalRef.current);
    };
  }, [layers, timelineRange, fetchAllEnabled, clearDisabled]);

  // Replay cursor change: refetch with updated time_end
  useEffect(() => {
    if (replay.active && replay.currentTime) {
      fetchAllEnabled();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [replay.currentTime]);
}
