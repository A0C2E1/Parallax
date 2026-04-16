/**
 * JammingPanel — compact info panel showing GPS jamming zone summary.
 *
 * Visible when the gps_jamming layer is enabled. Shows zone count,
 * most severe zone, affected aircraft, and last detection time.
 */

import { useEffect, useState } from 'react';
import { WifiOff } from 'lucide-react';
import useStore from '../../store';
import { fetchJSON } from '../../api/client';
import './jamming-panel.css';

const POLL_MS = 30_000;

export default function JammingPanel() {
  const jammingEnabled = useStore((s) => s.layers.gps_jamming);
  const [data, setData] = useState(null);

  useEffect(() => {
    if (!jammingEnabled) return;

    let cancelled = false;

    async function poll() {
      try {
        const gj = await fetchJSON('/geojson/jamming', { limit: 200 });
        if (cancelled) return;

        const features = gj?.features || [];
        const zones = features.filter((f) => f.geometry?.type === 'Point');

        if (zones.length === 0) {
          setData(null);
          return;
        }

        // Find most severe zone
        let worst = zones[0];
        for (const z of zones) {
          if ((z.properties?.degradation_ratio || 0) > (worst.properties?.degradation_ratio || 0)) {
            worst = z;
          }
        }

        const totalAffected = zones.reduce(
          (sum, z) => sum + (z.properties?.degraded_aircraft || 0), 0,
        );

        setData({
          zoneCount: zones.length,
          worstRatio: worst.properties?.degradation_ratio || 0,
          worstLocation: worst.geometry?.coordinates
            ? `${worst.geometry.coordinates[1].toFixed(2)}, ${worst.geometry.coordinates[0].toFixed(2)}`
            : '—',
          totalAffected,
          lastDetection: worst.properties?.timestamp || null,
        });
      } catch {
        /* ignore */
      }
    }

    poll();
    const id = setInterval(poll, POLL_MS);
    return () => { cancelled = true; clearInterval(id); };
  }, [jammingEnabled]);

  if (!jammingEnabled || !data) return null;

  const severityPct = Math.round(data.worstRatio * 100);
  const severityClass = severityPct > 50 ? 'severe' : severityPct > 25 ? 'moderate' : 'mild';

  return (
    <div className="jamming-panel">
      <div className="jamming-panel__header">
        <WifiOff size={12} />
        <span>GPS Jamming</span>
        <span className={`jamming-panel__badge jamming-panel__badge--${severityClass}`}>
          {data.zoneCount} zone{data.zoneCount !== 1 ? 's' : ''}
        </span>
      </div>

      <div className="jamming-panel__body">
        <div className="jamming-panel__row">
          <span className="jamming-panel__label">Most severe</span>
          <span className={`jamming-panel__value jamming-panel__value--${severityClass}`}>
            {severityPct}%
          </span>
        </div>
        <div className="jamming-panel__row">
          <span className="jamming-panel__label">Location</span>
          <span className="jamming-panel__value">{data.worstLocation}</span>
        </div>
        <div className="jamming-panel__row">
          <span className="jamming-panel__label">Aircraft affected</span>
          <span className="jamming-panel__value">{data.totalAffected}</span>
        </div>
        {data.lastDetection && (
          <div className="jamming-panel__row">
            <span className="jamming-panel__label">Last detected</span>
            <span className="jamming-panel__value">
              {formatAge(data.lastDetection)}
            </span>
          </div>
        )}
      </div>
    </div>
  );
}

function formatAge(ts) {
  const diff = Date.now() - new Date(ts).getTime();
  const mins = Math.floor(diff / 60_000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}
