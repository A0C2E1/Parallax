/**
 * DeltaPanel — Crucix-inspired "what changed" view.
 *
 * Shows per-source observation deltas, regional hotspots, and change
 * records from the most recent sweep comparison.
 */

import { useEffect, useState, useMemo } from 'react';
import { TrendingUp, TrendingDown, Minus, MapPin } from 'lucide-react';
import clsx from 'clsx';
import useStore from '../../store';
import './delta.css';

export default function DeltaPanel() {
  const delta = useStore((s) => s.delta);
  const fetchDelta = useStore((s) => s.fetchDelta);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    fetchDelta();
    const id = setInterval(fetchDelta, 30_000);
    return () => clearInterval(id);
  }, [fetchDelta]);

  if (!delta || delta.current_sweep_id === 'none') {
    return (
      <section className="delta-panel">
        <h3 className="delta-panel__heading">Sweep Delta</h3>
        <div className="delta-panel__empty">No delta data yet</div>
      </section>
    );
  }

  const newObs = delta.new_observations || 0;
  const gone = delta.disappeared_observations || 0;
  const escalations = (delta.records || []).filter(
    (r) => r.delta_type === 'escalated',
  ).length;

  return (
    <section className="delta-panel">
      <button
        className="delta-panel__heading delta-panel__heading--btn"
        onClick={() => setExpanded((e) => !e)}
      >
        <span>Sweep Delta</span>
        <span className="delta-panel__summary">
          <span className="delta-num delta-num--new">+{newObs}</span>
          <span className="delta-sep">|</span>
          <span className="delta-num delta-num--gone">-{gone}</span>
          <span className="delta-sep">|</span>
          <span className="delta-num delta-num--esc">{escalations} esc</span>
        </span>
      </button>

      {expanded && (
        <div className="delta-panel__body">
          <SourceDeltas deltas={delta.source_deltas || {}} />
          <ChangeRecords records={delta.records || []} />
        </div>
      )}
    </section>
  );
}

/* ----- Per-source delta bars ----- */

function SourceDeltas({ deltas }) {
  const entries = useMemo(
    () =>
      Object.entries(deltas)
        .filter(([, v]) => v.delta !== 0)
        .sort((a, b) => Math.abs(b[1].delta) - Math.abs(a[1].delta)),
    [deltas],
  );

  if (entries.length === 0) return null;

  const maxCount = Math.max(...entries.map(([, v]) => Math.max(v.current, v.previous)), 1);

  return (
    <div className="delta-sources">
      {entries.map(([source, data]) => {
        const isUp = data.delta > 0;
        return (
          <div key={source} className="delta-source-row">
            <span className="delta-source-label">
              {source.replace('api_', '').toUpperCase()}
            </span>
            <div className="delta-source-bars">
              <div
                className="delta-bar delta-bar--prev"
                style={{ width: `${(data.previous / maxCount) * 100}%` }}
              />
              <div
                className={clsx('delta-bar', isUp ? 'delta-bar--up' : 'delta-bar--down')}
                style={{ width: `${(data.current / maxCount) * 100}%` }}
              />
            </div>
            <span className={clsx('delta-source-num', isUp ? 'delta-num--new' : 'delta-num--gone')}>
              {isUp ? '+' : ''}{data.delta}
            </span>
          </div>
        );
      })}
    </div>
  );
}

/* ----- Change records ----- */

const TYPE_BADGES = {
  new: { label: 'NEW', cls: 'badge--new' },
  escalated: { label: 'ESC', cls: 'badge--esc' },
  de_escalated: { label: 'DE-ESC', cls: 'badge--deesc' },
  disappeared: { label: 'GONE', cls: 'badge--gone' },
};

function ChangeRecords({ records }) {
  if (records.length === 0) return null;

  return (
    <div className="delta-records">
      {records.slice(0, 10).map((rec, i) => {
        const badge = TYPE_BADGES[rec.delta_type] || TYPE_BADGES.new;
        return (
          <div key={i} className="delta-record">
            <span className={clsx('delta-record__dot', `delta-record__dot--${rec.severity}`)} />
            <span className={clsx('delta-record__badge', badge.cls)}>
              {badge.label}
            </span>
            <span className="delta-record__desc">{rec.description}</span>
            {rec.lat != null && (
              <button
                className="delta-record__locate"
                title="Zoom to region"
                onClick={() => {
                  useStore.getState().setMapState({
                    center: [rec.lon, rec.lat],
                    zoom: 8,
                  });
                }}
              >
                <MapPin size={11} />
              </button>
            )}
          </div>
        );
      })}
    </div>
  );
}
