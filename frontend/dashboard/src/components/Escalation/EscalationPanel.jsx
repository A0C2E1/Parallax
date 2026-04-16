/**
 * EscalationPanel — slide-in panel showing escalation trend for a selected region.
 *
 * Displays: region ID, location, escalation score gauge, rate change bar chart,
 * domain breakdown, event density sparkline, and status badge.
 */

import { useState, useEffect, useMemo, memo } from 'react';
import { X, TrendingUp, TrendingDown, Minus, MapPin, Activity, BarChart3 } from 'lucide-react';
import { format } from 'date-fns';
import clsx from 'clsx';
import { fetchJSON } from '../../api/client';
import './escalation-panel.css';

const STATUS_CONFIG = {
  escalating:    { label: 'Escalating',    color: '#ef4444', icon: TrendingUp, explanation: 'Event rate increasing above threshold' },
  new_hotspot:   { label: 'New Hotspot',   color: '#f59e0b', icon: TrendingUp, explanation: 'Newly identified area of elevated activity' },
  de_escalating: { label: 'De-escalating', color: '#3b82f6', icon: TrendingDown, explanation: 'Event rate declining from peak' },
  cooling:       { label: 'Cooling',       color: '#6b7280', icon: Minus, explanation: 'Activity returning to baseline levels' },
  stable:        { label: 'Stable',        color: '#22c55e', icon: Minus, explanation: 'Normal activity levels' },
};

function ScoreGauge({ score }) {
  const normalized = ((score + 1) / 2) * 100; // -1..+1 → 0..100
  const gaugeColor = score > 0.3 ? '#ef4444' : score > 0 ? '#f59e0b' : score > -0.3 ? '#3b82f6' : '#22c55e';

  return (
    <div className="escalation-gauge">
      <div className="escalation-gauge__labels">
        <span>-1</span>
        <span>0</span>
        <span>+1</span>
      </div>
      <div className="escalation-gauge__track">
        <div
          className="escalation-gauge__fill"
          style={{ width: `${normalized}%`, backgroundColor: gaugeColor }}
        />
        <div
          className="escalation-gauge__needle"
          style={{ left: `${normalized}%` }}
        />
      </div>
      <div className="escalation-gauge__value" style={{ color: gaugeColor }}>
        {score >= 0 ? '+' : ''}{score.toFixed(2)}
      </div>
    </div>
  );
}

function RateChart({ baseline, current, domains }) {
  const maxRate = Math.max(baseline, current, 1);

  return (
    <div className="escalation-rate">
      <div className="escalation-rate__bars">
        <div className="escalation-rate__bar-group">
          <div
            className="escalation-rate__bar escalation-rate__bar--baseline"
            style={{ height: `${(baseline / maxRate) * 100}%` }}
          />
          <span className="escalation-rate__bar-label">Baseline</span>
          <span className="escalation-rate__bar-value">{baseline.toFixed(1)}</span>
        </div>
        <div className="escalation-rate__bar-group">
          <div
            className="escalation-rate__bar escalation-rate__bar--current"
            style={{ height: `${(current / maxRate) * 100}%` }}
          />
          <span className="escalation-rate__bar-label">Current</span>
          <span className="escalation-rate__bar-value">{current.toFixed(1)}</span>
        </div>
      </div>
    </div>
  );
}

function DomainBreakdown({ domains }) {
  if (!domains || !Object.keys(domains).length) return null;

  const total = Object.values(domains).reduce((s, v) => s + v, 0) || 1;

  return (
    <div className="escalation-domains">
      {Object.entries(domains)
        .sort(([, a], [, b]) => b - a)
        .map(([domain, count]) => (
          <div key={domain} className="escalation-domains__row">
            <span className="escalation-domains__name">{domain}</span>
            <div className="escalation-domains__bar-track">
              <div
                className="escalation-domains__bar-fill"
                style={{ width: `${(count / total) * 100}%` }}
              />
            </div>
            <span className="escalation-domains__count">{count}</span>
          </div>
        ))}
    </div>
  );
}

function Sparkline({ data }) {
  if (!data || data.length < 2) return null;

  const max = Math.max(...data, 1);
  const width = 200;
  const height = 32;
  const step = width / (data.length - 1);

  const points = data.map((v, i) => `${i * step},${height - (v / max) * height}`).join(' ');

  return (
    <svg className="escalation-sparkline" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none">
      <polyline
        points={points}
        fill="none"
        stroke="var(--accent-cyan)"
        strokeWidth="1.5"
      />
      <polyline
        points={`0,${height} ${points} ${width},${height}`}
        fill="rgba(6, 182, 212, 0.1)"
        stroke="none"
      />
    </svg>
  );
}

function EscalationPanel({ region, onClose }) {
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!region?.region_id) return;
    let cancelled = false;

    async function load() {
      setLoading(true);
      try {
        const data = await fetchJSON(`/correlation/escalation/map`, {
          region_id: region.region_id,
        });
        if (cancelled) return;
        const item = Array.isArray(data) ? data[0] : data.region || data;
        setDetail(item);
      } catch (err) {
        console.error('Failed to fetch escalation detail:', err);
      }
      if (!cancelled) setLoading(false);
    }

    load();
    return () => { cancelled = true; };
  }, [region?.region_id]);

  if (!region) return null;

  const merged = { ...region, ...detail };
  const status = merged.status || 'stable';
  const cfg = STATUS_CONFIG[status] || STATUS_CONFIG.stable;
  const StatusIcon = cfg.icon;

  return (
    <aside className="escalation-panel slide-in-right">
      <button className="escalation-panel__close" onClick={onClose}>
        <X size={16} />
      </button>

      {/* Header */}
      <div className="escalation-panel__header">
        <MapPin size={14} />
        <span className="escalation-panel__region-name">
          {merged.name || merged.region_id}
        </span>
        {merged.center && (
          <span className="escalation-panel__coords">
            {merged.center.lat?.toFixed(2)}°, {merged.center.lon?.toFixed(2)}°
          </span>
        )}
      </div>

      {/* Status badge */}
      <div className="escalation-panel__status" style={{ borderColor: cfg.color }}>
        <StatusIcon size={14} style={{ color: cfg.color }} />
        <span className="escalation-panel__status-label" style={{ color: cfg.color }}>
          {cfg.label}
        </span>
        <span className="escalation-panel__status-explain">{cfg.explanation}</span>
      </div>

      {loading ? (
        <div className="escalation-panel__loading">Loading region data…</div>
      ) : (
        <>
          {/* Score gauge */}
          <div className="escalation-panel__section">
            <h4 className="escalation-panel__section-title">
              <Activity size={12} /> Escalation Score
            </h4>
            <ScoreGauge score={merged.escalation_score ?? 0} />
          </div>

          {/* Rate change */}
          {(merged.baseline_rate != null || merged.current_rate != null) && (
            <div className="escalation-panel__section">
              <h4 className="escalation-panel__section-title">
                <BarChart3 size={12} /> Event Rate
              </h4>
              <RateChart
                baseline={merged.baseline_rate ?? 0}
                current={merged.current_rate ?? 0}
              />
            </div>
          )}

          {/* Domain breakdown */}
          {merged.domain_counts && (
            <div className="escalation-panel__section">
              <h4 className="escalation-panel__section-title">Domain Breakdown</h4>
              <DomainBreakdown domains={merged.domain_counts} />
            </div>
          )}

          {/* Sparkline */}
          {merged.density_history && (
            <div className="escalation-panel__section">
              <h4 className="escalation-panel__section-title">
                Event Density (14 days)
              </h4>
              <Sparkline data={merged.density_history} />
            </div>
          )}
        </>
      )}
    </aside>
  );
}

export default memo(EscalationPanel);
