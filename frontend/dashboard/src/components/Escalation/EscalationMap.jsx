/**
 * EscalationMap — map overlay showing regional escalation status.
 *
 * Renders rectangle overlays on the map for regions with non-stable status.
 * Colors by escalation status with pulsing/fading animations.
 * Click opens EscalationPanel with region details.
 *
 * Fetches from: GET /api/v1/correlation/escalation/map
 */

import { useState, useEffect, useCallback, useRef, memo } from 'react';
import { fetchJSON } from '../../api/client';
import './escalation-map.css';

const POLL_MS = 15_000;

const STATUS_STYLES = {
  escalating:    { color: '#ef4444', className: 'escalation-region--escalating' },
  new_hotspot:   { color: '#f59e0b', className: 'escalation-region--hotspot' },
  de_escalating: { color: '#3b82f6', className: 'escalation-region--deescalating' },
  cooling:       { color: '#6b7280', className: 'escalation-region--cooling' },
};

function projectToPixel(map, lon, lat) {
  if (!map) return { x: 0, y: 0 };
  const point = map.project([lon, lat]);
  return { x: point.x, y: point.y };
}

function EscalationMap({ mapRef, onSelectRegion }) {
  const [regions, setRegions] = useState([]);
  const [viewport, setViewport] = useState(null);
  const rafRef = useRef(null);

  // Fetch escalation map data
  useEffect(() => {
    let cancelled = false;

    async function poll() {
      try {
        const data = await fetchJSON('/correlation/escalation/map');
        if (cancelled) return;
        const items = Array.isArray(data) ? data : data.regions || [];
        setRegions(items.filter((r) => r.status && r.status !== 'stable'));
      } catch (err) {
        console.error('Failed to fetch escalation map:', err);
      }
    }

    poll();
    const id = setInterval(poll, POLL_MS);
    return () => { cancelled = true; clearInterval(id); };
  }, []);

  // Re-project on map move
  const updateProjection = useCallback(() => {
    const map = mapRef?.current?.getMap?.() || mapRef?.current;
    if (!map) return;
    setViewport({ ts: Date.now() }); // trigger re-render
  }, [mapRef]);

  useEffect(() => {
    const map = mapRef?.current?.getMap?.() || mapRef?.current;
    if (!map) return;

    const onMove = () => {
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
      rafRef.current = requestAnimationFrame(updateProjection);
    };

    map.on('move', onMove);
    map.on('zoom', onMove);
    updateProjection();

    return () => {
      map.off('move', onMove);
      map.off('zoom', onMove);
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
    };
  }, [mapRef, updateProjection]);

  const map = mapRef?.current?.getMap?.() || mapRef?.current;
  if (!map || regions.length === 0) return null;

  return (
    <div className="escalation-map-overlay">
      {regions.map((region) => {
        const { bounds, status, escalation_score, region_id } = region;
        if (!bounds) return null;

        const style = STATUS_STYLES[status] || STATUS_STYLES.cooling;
        const absScore = Math.abs(escalation_score ?? 0.5);
        const opacity = Math.max(0.15, Math.min(0.7, absScore));

        // Project grid cell corners to pixel coordinates
        const topLeft = projectToPixel(map, bounds.min_lon, bounds.max_lat);
        const bottomRight = projectToPixel(map, bounds.max_lon, bounds.min_lat);

        const width = bottomRight.x - topLeft.x;
        const height = bottomRight.y - topLeft.y;

        if (width < 2 || height < 2) return null;

        return (
          <div
            key={region_id || `${bounds.min_lon}-${bounds.min_lat}`}
            className={`escalation-region ${style.className}`}
            style={{
              left: topLeft.x,
              top: topLeft.y,
              width,
              height,
              backgroundColor: style.color,
              opacity,
              borderColor: style.color,
            }}
            onClick={() => onSelectRegion?.(region)}
            title={`${region.name || region_id} — ${status} (${(escalation_score ?? 0).toFixed(2)})`}
          >
            <span className="escalation-region__label">
              {region.name || region_id}
            </span>
          </div>
        );
      })}
    </div>
  );
}

export default memo(EscalationMap);
