/**
 * RecurrencePanel — sidebar/timeline-adjacent panel listing detected periodic
 * event patterns with strength indicators, period labels, and domain dots.
 *
 * Fetches from: GET /api/v1/correlation/recurrence
 */

import { useState, useEffect, useCallback, useMemo, memo } from 'react';
import {
  X, Repeat, MapPin, Clock, ChevronDown, ChevronUp, Activity,
} from 'lucide-react';
import { format } from 'date-fns';
import clsx from 'clsx';
import { getRecurrencePatterns } from '../../api/correlation';
import RecurrenceChart from './RecurrenceChart';
import './recurrence-panel.css';

const POLL_MS = 60_000;

const DOMAIN_COLORS = {
  conflict: '#ef4444',
  thermal: '#f97316',
  flight: '#06b6d4',
  maritime: '#3b82f6',
  orbital: '#a855f7',
  radiation: '#eab308',
  electronic_warfare: '#ec4899',
  rf_local: '#8b5cf6',
  sdr: '#14b8a6',
  rf: '#10b981',
  local: '#8b5cf6',
  environmental: '#84cc16',
};

function formatPeriod(seconds) {
  if (seconds == null) return '—';
  const hours = seconds / 3600;
  if (hours < 1) return `~${Math.round(seconds / 60)}m`;
  if (hours < 2) return `~${hours.toFixed(1)}h`;
  if (Math.abs(hours - 24) < 2) return 'Every ~24h';
  if (Math.abs(hours - 168) < 12) return 'Weekly';
  if (Math.abs(hours - 12) < 1.5) return 'Every ~12h';
  if (hours < 48) return `Every ~${Math.round(hours)}h`;
  return `Every ~${Math.round(hours / 24)}d`;
}

function strengthLabel(s) {
  if (s >= 0.8) return 'Strong';
  if (s >= 0.5) return 'Moderate';
  if (s >= 0.3) return 'Weak';
  return 'Marginal';
}

function strengthColor(s) {
  if (s >= 0.8) return 'var(--score-high, #22c55e)';
  if (s >= 0.5) return 'var(--score-medium, #f59e0b)';
  return 'var(--score-low, #ef4444)';
}

function RecurrencePanel({ onClose }) {
  const [patterns, setPatterns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [expanded, setExpanded] = useState(null);
  const [sortBy, setSortBy] = useState('strength'); // 'strength' | 'period' | 'count'
  const [minStrength, setMinStrength] = useState(0.3);

  // Fetch recurrence patterns
  useEffect(() => {
    let cancelled = false;

    async function poll() {
      try {
        const data = await getRecurrencePatterns({ min_strength: minStrength });
        if (cancelled) return;
        const items = Array.isArray(data) ? data : data.patterns || [];
        setPatterns(items);
      } catch (err) {
        console.error('Failed to fetch recurrence patterns:', err);
      }
      if (!cancelled) setLoading(false);
    }

    poll();
    const id = setInterval(poll, POLL_MS);
    return () => { cancelled = true; clearInterval(id); };
  }, [minStrength]);

  // Close on Escape
  useEffect(() => {
    const handler = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [onClose]);

  // Sort
  const sorted = useMemo(() => {
    const list = [...patterns];
    list.sort((a, b) => {
      if (sortBy === 'strength') {
        return (b.autocorrelation_strength ?? 0) - (a.autocorrelation_strength ?? 0);
      }
      if (sortBy === 'period') {
        return (a.period_seconds ?? 0) - (b.period_seconds ?? 0);
      }
      return (b.event_count ?? 0) - (a.event_count ?? 0);
    });
    return list;
  }, [patterns, sortBy]);

  const handleToggle = useCallback((id) => {
    setExpanded((prev) => (prev === id ? null : id));
  }, []);

  return (
    <div className="recurrence-overlay fade-in" onClick={onClose}>
      <div
        className="recurrence-panel slide-in-right"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <header className="recurrence__header">
          <div className="recurrence__title">
            <Repeat size={14} />
            <span>Recurring Patterns</span>
            <span className="recurrence__count">{patterns.length}</span>
          </div>
          <button className="recurrence__close" onClick={onClose}>
            <X size={14} />
          </button>
        </header>

        {/* Toolbar */}
        <div className="recurrence__toolbar">
          {/* Strength filter */}
          <div className="recurrence__filter">
            <label className="recurrence__filter-label">Min strength</label>
            <input
              type="range"
              min="0"
              max="1"
              step="0.05"
              value={minStrength}
              onChange={(e) => setMinStrength(parseFloat(e.target.value))}
            />
            <span className="recurrence__filter-val">
              {(minStrength * 100).toFixed(0)}%
            </span>
          </div>

          {/* Sort */}
          <div className="recurrence__sort">
            {['strength', 'period', 'count'].map((s) => (
              <button
                key={s}
                className={clsx('recurrence__sort-btn', sortBy === s && 'recurrence__sort-btn--active')}
                onClick={() => setSortBy(s)}
              >
                {s === 'strength' ? 'Strength' : s === 'period' ? 'Period' : 'Events'}
              </button>
            ))}
          </div>
        </div>

        {/* Body */}
        <div className="recurrence__body">
          {loading && (
            <div className="recurrence__loading">Loading recurrence data…</div>
          )}

          {!loading && sorted.length === 0 && (
            <div className="recurrence__empty">
              No recurring patterns detected above {(minStrength * 100).toFixed(0)}% strength.
            </div>
          )}

          {sorted.map((p) => {
            const id = p.pattern_id || p.id;
            const isExpanded = expanded === id;
            const strength = p.autocorrelation_strength ?? 0;
            const domains = p.source_types || p.domains || [];

            return (
              <div
                key={id}
                className={clsx('recurrence-card', isExpanded && 'recurrence-card--expanded')}
              >
                {/* Card header */}
                <div
                  className="recurrence-card__header"
                  onClick={() => handleToggle(id)}
                >
                  {/* Region indicator */}
                  <div className="recurrence-card__region">
                    <MapPin size={11} />
                    <span>
                      {p.region_label ||
                        (p.region
                          ? `(${p.region.lat?.toFixed(1)}, ${p.region.lon?.toFixed(1)})`
                          : p.region_id || '—')}
                    </span>
                  </div>

                  {/* Period */}
                  <span className="recurrence-card__period">
                    <Clock size={10} />
                    {formatPeriod(p.period_seconds)}
                  </span>

                  {/* Strength bar */}
                  <div className="recurrence-card__strength">
                    <div className="recurrence-card__strength-track">
                      <div
                        className="recurrence-card__strength-fill"
                        style={{
                          width: `${strength * 100}%`,
                          background: strengthColor(strength),
                        }}
                      />
                    </div>
                    <span
                      className="recurrence-card__strength-label"
                      style={{ color: strengthColor(strength) }}
                    >
                      {strengthLabel(strength)}
                    </span>
                  </div>

                  <span className="recurrence-card__chevron">
                    {isExpanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
                  </span>
                </div>

                {/* Quick stats */}
                <div className="recurrence-card__stats">
                  <span className="recurrence-card__stat">
                    <Activity size={9} />
                    {p.event_count ?? 0} events
                  </span>

                  {p.first_occurrence && p.last_occurrence && (
                    <span className="recurrence-card__stat">
                      {format(new Date(p.first_occurrence), 'MM-dd')}
                      {' → '}
                      {format(new Date(p.last_occurrence), 'MM-dd')}
                    </span>
                  )}

                  {/* Domain dots */}
                  <span className="recurrence-card__domains">
                    {(Array.isArray(domains) ? domains : Object.keys(domains)).map((d) => (
                      <span
                        key={d}
                        className="recurrence-card__domain-dot"
                        style={{ background: DOMAIN_COLORS[d] || '#6b7280' }}
                        title={d}
                      />
                    ))}
                  </span>

                  {/* Confidence */}
                  {p.confidence != null && (
                    <span
                      className="recurrence-card__confidence"
                      style={{ color: strengthColor(p.confidence) }}
                    >
                      {(p.confidence * 100).toFixed(0)}%
                    </span>
                  )}
                </div>

                {/* Expanded: overlaid period chart */}
                {isExpanded && (
                  <div className="recurrence-card__detail">
                    <RecurrenceChart patternId={id} periodSeconds={p.period_seconds} />
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

export default memo(RecurrencePanel);
