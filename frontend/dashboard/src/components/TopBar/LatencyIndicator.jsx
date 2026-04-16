/**
 * LatencyIndicator — compact end-to-end pipeline latency display.
 *
 * Shows the p50 total latency with colour coding:
 * - Green  <1 000 ms
 * - Yellow  1 000–5 000 ms
 * - Red    >5 000 ms (exceeds <5 s target)
 *
 * Tooltip expands to show the full breakdown (ingestion/db/total with p50/p95).
 * Polls GET /api/v1/health/latency every 10 s.
 */

import { useEffect, useState } from 'react';
import { Timer } from 'lucide-react';
import { fetchJSON } from '../../api/client';
import './topbar.css';

export default function LatencyIndicator() {
  const [stats, setStats] = useState(null);
  const [showTooltip, setShowTooltip] = useState(false);

  useEffect(() => {
    let cancelled = false;

    async function poll() {
      try {
        const data = await fetchJSON('/health/latency');
        if (!cancelled) setStats(data);
      } catch {
        /* ignore */
      }
    }

    poll();
    const id = setInterval(poll, 10_000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, []);

  if (!stats || stats.count === 0) return null;

  const p50 = stats.total_p50 || 0;
  const color = p50 < 1000 ? '#22c55e' : p50 < 5000 ? '#f59e0b' : '#ef4444';

  return (
    <span
      className="latency-indicator"
      onMouseEnter={() => setShowTooltip(true)}
      onMouseLeave={() => setShowTooltip(false)}
      style={{ color }}
    >
      <Timer size={12} />
      <span className="latency-indicator__value">
        {p50 < 1000 ? `${Math.round(p50)}ms` : `${(p50 / 1000).toFixed(1)}s`}
      </span>

      {showTooltip && (
        <div className="latency-tooltip fade-in">
          <div className="latency-tooltip__title">Pipeline Latency</div>
          <table className="latency-tooltip__table">
            <thead>
              <tr>
                <th />
                <th>p50</th>
                <th>p95</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Ingestion</td>
                <td>{fmtMs(stats.ingestion_p50)}</td>
                <td>{fmtMs(stats.ingestion_p95)}</td>
              </tr>
              <tr>
                <td>Database</td>
                <td>{fmtMs(stats.db_p50)}</td>
                <td>{fmtMs(stats.db_p95)}</td>
              </tr>
              <tr>
                <td>Total E2E</td>
                <td>{fmtMs(stats.total_p50)}</td>
                <td>{fmtMs(stats.total_p95)}</td>
              </tr>
            </tbody>
          </table>
          <div className="latency-tooltip__footer">
            <span>Max: {fmtMs(stats.total_max)}</span>
            <span>&lt;5s: {stats.under_5s_pct}%</span>
            <span>n={stats.count}</span>
          </div>
        </div>
      )}
    </span>
  );
}

function fmtMs(ms) {
  if (ms == null) return '—';
  return ms < 1000 ? `${Math.round(ms)}ms` : `${(ms / 1000).toFixed(1)}s`;
}
