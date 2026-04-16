/**
 * CSIHeatmap — map layer rendering CSI sensing zones per node.
 *
 * Each node with a known position is shown as a coloured circle:
 * - Green: normal
 * - Amber: presence detected
 * - Red: anomaly or environment change
 *
 * Click a zone to open the CSI detail panel.
 */

import { useEffect, useRef } from 'react';
import useStore from '../../store';
import { getCSIStatus } from '../../api/csi';

const POLL_MS = 5_000;
const CSI_ZONE_RADIUS_M = 20; // ~20m indoor sensing range

// Known ESP32-S3 positions (set during deployment — update for your space)
const NODE_POSITIONS = {
  'esp32-csi-01': { lat: 33.500, lon: 35.500 },
  'esp32-csi-02': { lat: 33.501, lon: 35.501 },
  'esp32-csi-03': { lat: 33.502, lon: 35.500 },
  'esp32-csi-04': { lat: 33.500, lon: 35.501 },
};

export default function CSIHeatmap({ mapRef }) {
  const csiEnabled = useStore((s) => s.layers.csi);
  const statusRef = useRef({});

  useEffect(() => {
    if (!csiEnabled) return;

    let cancelled = false;
    const poll = async () => {
      try {
        const data = await getCSIStatus();
        if (!cancelled) {
          statusRef.current = data.nodes || {};
          updateMapSource(mapRef.current, statusRef.current);
        }
      } catch { /* ignore */ }
    };

    poll();
    const id = setInterval(poll, POLL_MS);
    return () => { cancelled = true; clearInterval(id); };
  }, [csiEnabled, mapRef]);

  return null; // renders via imperative map updates
}

function updateMapSource(map, nodeStatus) {
  if (!map || !map.isStyleLoaded()) return;

  const features = [];

  for (const [nodeId, pos] of Object.entries(NODE_POSITIONS)) {
    const status = nodeStatus[nodeId] || {};
    const pr = status.presence || {};
    const mo = status.motion_anomaly || {};
    const fp = status.fingerprint || {};

    let color = '#22c55e'; // green = normal
    if (fp.environment_changed) color = '#ef4444';
    else if (mo.is_anomalous) color = '#ef4444';
    else if (pr.present) color = '#f59e0b';

    const opacity = pr.probability != null ? Math.max(0.3, pr.probability) : 0.3;

    features.push({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [pos.lon, pos.lat] },
      properties: {
        node_id: nodeId,
        color,
        opacity,
        presence: pr.present || false,
        anomaly: mo.is_anomalous || false,
        changed: fp.environment_changed || false,
      },
    });
  }

  // Add/update source
  let src = map.getSource('csi-zones');
  if (!src) {
    map.addSource('csi-zones', {
      type: 'geojson',
      data: { type: 'FeatureCollection', features },
    });

    map.addLayer({
      id: 'csi-zones-layer',
      type: 'circle',
      source: 'csi-zones',
      paint: {
        'circle-radius': 14,
        'circle-color': ['get', 'color'],
        'circle-opacity': ['get', 'opacity'],
        'circle-stroke-width': 2,
        'circle-stroke-color': '#0a0e17',
      },
    });
  } else {
    src.setData({ type: 'FeatureCollection', features });
  }
}
