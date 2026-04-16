/**
 * AlertCard — individual alert card in the feed.
 *
 * Displays alert tier, event type, relative timestamp, source/domain counts,
 * and a confidence bar. FLASH alerts pulse red.
 *
 * Memoised to avoid re-rendering the entire feed on unrelated store changes.
 */

import { memo } from 'react';
import { formatDistanceToNow } from 'date-fns';
import { Layers, Globe } from 'lucide-react';
import clsx from 'clsx';
import './sidebar.css';

const TIER_COLORS = {
  flash: '#ef4444',
  priority: '#f59e0b',
  routine: '#3b82f6',
};

const AlertCard = memo(function AlertCard({ event, onClick, isSelected }) {
  const tier = event.alert_tier || 'routine';
  const tierColor = TIER_COLORS[tier] || TIER_COLORS.routine;

  const ts = event.created_at || event.time_window_start;
  let relTime = '';
  try {
    relTime = formatDistanceToNow(new Date(ts), { addSuffix: true });
  } catch {
    relTime = '';
  }

  const confidence = event.confidence_score ?? 0;

  return (
    <button
      className={clsx('alert-card', {
        'alert-card--selected': isSelected,
        'alert-card--flash': tier === 'flash',
      })}
      style={{ borderLeftColor: tierColor }}
      onClick={onClick}
      type="button"
    >
      {/* Tier badge */}
      <div className="alert-card__top">
        <span
          className="alert-card__tier"
          style={{ color: tierColor, borderColor: `${tierColor}44` }}
        >
          {tier.toUpperCase()}
        </span>
        <span className="alert-card__time">{relTime}</span>
      </div>

      {/* Event type */}
      <div className="alert-card__type">
        {event.event_type_candidate || 'Unknown event'}
      </div>

      {/* Metadata row */}
      <div className="alert-card__meta">
        <span className="alert-card__meta-item">
          <Layers size={11} />
          {event.source_count ?? 0} sources
        </span>
        <span className="alert-card__meta-item">
          <Globe size={11} />
          {event.domain_count ?? 0} domains
        </span>
      </div>

      {/* Confidence bar */}
      <div className="alert-card__bar-track">
        <div
          className="alert-card__bar-fill"
          style={{
            width: `${Math.round(confidence * 100)}%`,
            background:
              confidence >= 0.7
                ? '#22c55e'
                : confidence >= 0.4
                  ? '#f59e0b'
                  : '#ef4444',
          }}
        />
      </div>
    </button>
  );
});

export default AlertCard;
