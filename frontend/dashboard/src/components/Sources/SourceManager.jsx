/**
 * SourceManager — dashboard panel for monitoring and configuring all data sources.
 *
 * Shows per-source: health, quality metrics, rate limit status, gaps, config.
 * Allows: enable/disable, test fetch, trigger backfill, adjust parameters.
 */

import { useEffect, useState } from 'react';
import { Database, ChevronDown, ChevronUp, Power, PowerOff, Zap, AlertTriangle, RefreshCw, X } from 'lucide-react';
import clsx from 'clsx';
import { fetchJSON, postJSON } from '../../api/client';
import './source-manager.css';

const POLL_MS = 30_000;

export default function SourceManager({ onClose }) {
  const [configs, setConfigs] = useState([]);
  const [quality, setQuality] = useState({});
  const [rateLimits, setRateLimits] = useState({});
  const [gaps, setGaps] = useState({});
  const [loading, setLoading] = useState(true);
  const [expanded, setExpanded] = useState(null);
  const [testing, setTesting] = useState(null);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const [c, q, r, g] = await Promise.all([
          fetchJSON('/sources/config/'),
          fetchJSON('/sources/quality'),
          fetchJSON('/sources/rate-limits'),
          fetchJSON('/sources/gaps'),
        ]);
        if (!cancelled) {
          setConfigs(c);
          setQuality(q);
          setRateLimits(r);
          setGaps(g);
          setLoading(false);
        }
      } catch { if (!cancelled) setLoading(false); }
    }

    load();
    const id = setInterval(load, POLL_MS);
    return () => { cancelled = true; clearInterval(id); };
  }, []);

  const handleToggle = async (sourceType, currentEnabled) => {
    try {
      if (currentEnabled) {
        await postJSON(`/sources/config/${sourceType}/disable`);
      } else {
        await postJSON(`/sources/config/${sourceType}/enable`);
      }
      setConfigs((prev) =>
        prev.map((c) => c.source_type === sourceType ? { ...c, enabled: !currentEnabled } : c),
      );
    } catch { /* ignore */ }
  };

  const handleTest = async (sourceType) => {
    setTesting(sourceType);
    try {
      const result = await postJSON(`/sources/config/${sourceType}/test`);
      alert(
        result.success
          ? `Test OK: ${result.observation_count} observation(s)`
          : `Test FAILED: ${result.error}`,
      );
    } catch (err) {
      alert(`Test error: ${err.message}`);
    }
    setTesting(null);
  };

  return (
    <div className="source-mgr-overlay fade-in" onClick={onClose}>
      <div className="source-mgr-panel slide-in-right" onClick={(e) => e.stopPropagation()}>
        <header className="source-mgr__header">
          <div className="source-mgr__title">
            <Database size={14} />
            <span>Source Manager</span>
            <span className="source-mgr__count">{configs.length} sources</span>
          </div>
          <button className="source-mgr__close" onClick={onClose}><X size={14} /></button>
        </header>

        <div className="source-mgr__body">
          {loading && <div className="source-mgr__loading">Loading sources...</div>}

          {!loading && configs.map((cfg) => {
            const q = quality[cfg.source_type] || {};
            const rl = rateLimits[cfg.source_type] || {};
            const isExpanded = expanded === cfg.source_type;
            const gapCount = (gaps.gaps_by_source || {})[cfg.source_type] || 0;

            return (
              <div key={cfg.source_type} className={clsx('source-card', !cfg.enabled && 'source-card--disabled')}>
                {/* Header row */}
                <div className="source-card__header">
                  <button
                    className={clsx('source-card__toggle', cfg.enabled ? 'source-card__toggle--on' : 'source-card__toggle--off')}
                    onClick={() => handleToggle(cfg.source_type, cfg.enabled)}
                    title={cfg.enabled ? 'Disable' : 'Enable'}
                  >
                    {cfg.enabled ? <Power size={12} /> : <PowerOff size={12} />}
                  </button>

                  <div className="source-card__info">
                    <span className="source-card__name">{cfg.source_type}</span>
                    <span className="source-card__desc">{cfg.description}</span>
                  </div>

                  <HealthDot status={q.health_status} />

                  <button
                    className="source-card__expand"
                    onClick={() => setExpanded(isExpanded ? null : cfg.source_type)}
                  >
                    {isExpanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
                  </button>
                </div>

                {/* Quick stats */}
                <div className="source-card__stats">
                  <Stat label="Rate" value={q.success_rate != null ? `${(q.success_rate * 100).toFixed(0)}%` : '—'} />
                  <Stat label="Age" value={q.data_age_seconds != null ? formatAge(q.data_age_seconds) : '—'} />
                  <Stat label="Conf" value={q.avg_confidence != null ? q.avg_confidence.toFixed(2) : '—'} />
                  <Stat label="Geo" value={q.geo_coverage_pct != null ? `${(q.geo_coverage_pct * 100).toFixed(0)}%` : '—'} />
                  {gapCount > 0 && <Stat label="Gaps" value={gapCount} warn />}
                  {rl.is_backed_off && <Stat label="429" value="BACKOFF" warn />}
                </div>

                {/* Expanded detail */}
                {isExpanded && (
                  <div className="source-card__detail">
                    <div className="source-card__detail-row">
                      <span>Sweeps</span>
                      <span>{q.sweeps_succeeded || 0}/{q.sweeps_attempted || 0}</span>
                    </div>
                    <div className="source-card__detail-row">
                      <span>Total observations</span>
                      <span>{(q.observations_total || 0).toLocaleString()}</span>
                    </div>
                    <div className="source-card__detail-row">
                      <span>Schema compliance</span>
                      <span>{q.schema_compliance_pct != null ? `${(q.schema_compliance_pct * 100).toFixed(0)}%` : '—'}</span>
                    </div>
                    <div className="source-card__detail-row">
                      <span>Volume trend</span>
                      <span>{q.volume_trend || '—'}</span>
                    </div>
                    <div className="source-card__detail-row">
                      <span>Rate limit</span>
                      <span>{rl.total_requests || 0} reqs, {rl.total_429s || 0} throttled</span>
                    </div>
                    {q.last_error && (
                      <div className="source-card__error">
                        <AlertTriangle size={10} /> {q.last_error}
                      </div>
                    )}

                    <div className="source-card__actions">
                      <button
                        className="source-card__action-btn"
                        onClick={() => handleTest(cfg.source_type)}
                        disabled={testing === cfg.source_type}
                      >
                        <Zap size={11} />
                        {testing === cfg.source_type ? 'Testing...' : 'Test Fetch'}
                      </button>
                      {gapCount > 0 && (
                        <button
                          className="source-card__action-btn"
                          onClick={() => postJSON(`/sources/gaps/${cfg.source_type}/backfill`).then(() => alert('Backfill queued'))}
                        >
                          <RefreshCw size={11} /> Backfill
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </div>
            );
          })}

          {/* Gap summary */}
          {gaps.total_gaps > 0 && (
            <div className="source-mgr__gap-summary">
              {gaps.total_gaps} gaps detected · {gaps.pending_backfills} pending · {gaps.total_gap_hours}h total
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function HealthDot({ status }) {
  const colors = { healthy: '#22c55e', degraded: '#f59e0b', unhealthy: '#ef4444', unknown: '#64748b' };
  return (
    <span
      className="source-card__health"
      style={{ background: colors[status] || colors.unknown }}
      title={status || 'unknown'}
    />
  );
}

function Stat({ label, value, warn }) {
  return (
    <span className={clsx('source-card__stat', warn && 'source-card__stat--warn')}>
      <span className="source-card__stat-label">{label}</span>
      <span className="source-card__stat-value">{value}</span>
    </span>
  );
}

function formatAge(seconds) {
  if (seconds < 60) return `${Math.round(seconds)}s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m`;
  return `${(seconds / 3600).toFixed(1)}h`;
}
