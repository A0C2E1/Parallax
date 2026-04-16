/**
 * PatternMatchBadge — compact badge shown on events that matched a pattern.
 *
 * Displays pattern name, match score, category icon, and expandable detail view.
 *
 * Fetches from: GET /api/v1/patterns/matches/recent
 */

import { useState, useEffect, useCallback, memo } from 'react';
import { Zap, Flame, Radio, Shield, Eye, AlertTriangle, ChevronDown, ChevronUp } from 'lucide-react';
import clsx from 'clsx';
import { fetchJSON } from '../../api/client';
import './pattern-match-badge.css';

const CATEGORY_ICONS = {
  strike:      Zap,
  fire:        Flame,
  signal:      Radio,
  defense:     Shield,
  surveillance: Eye,
  default:     AlertTriangle,
};

function scoreColor(score) {
  if (score >= 0.8) return 'var(--score-high, #22c55e)';
  if (score >= 0.5) return 'var(--score-medium, #f59e0b)';
  return 'var(--score-low, #ef4444)';
}

function PatternMatchBadge({ eventId, patternMatch }) {
  const [match, setMatch] = useState(patternMatch || null);
  const [expanded, setExpanded] = useState(false);
  const [loading, setLoading] = useState(!patternMatch);

  // Fetch match data if not provided as prop
  useEffect(() => {
    if (patternMatch || !eventId) return;
    let cancelled = false;

    async function load() {
      try {
        const data = await fetchJSON('/patterns/matches/recent', {
          event_id: eventId,
        });
        if (cancelled) return;
        const matches = Array.isArray(data) ? data : data.matches || [];
        if (matches.length > 0) setMatch(matches[0]);
      } catch (err) {
        console.error('Failed to fetch pattern match:', err);
      }
      if (!cancelled) setLoading(false);
    }

    load();
    return () => { cancelled = true; };
  }, [eventId, patternMatch]);

  const toggleExpand = useCallback(() => setExpanded((v) => !v), []);

  if (loading || !match) return null;

  const category = match.category || match.pattern_category || 'default';
  const Icon = CATEGORY_ICONS[category] || CATEGORY_ICONS.default;
  const score = match.match_score ?? match.score ?? 0;
  const name = match.pattern_name || match.name || 'Unknown Pattern';

  return (
    <div className={clsx('pattern-badge', { 'pattern-badge--expanded': expanded })}>
      <button className="pattern-badge__header" onClick={toggleExpand}>
        <Icon size={12} className="pattern-badge__icon" />
        <span className="pattern-badge__name">{name}</span>
        <span
          className="pattern-badge__score"
          style={{ color: scoreColor(score) }}
        >
          {(score * 100).toFixed(0)}%
        </span>
        {expanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
      </button>

      {expanded && (
        <div className="pattern-badge__detail">
          {match.template_name && (
            <div className="pattern-badge__row">
              <span className="pattern-badge__label">Template</span>
              <span className="pattern-badge__value">{match.template_name}</span>
            </div>
          )}
          <div className="pattern-badge__row">
            <span className="pattern-badge__label">Category</span>
            <span className="pattern-badge__value">{category}</span>
          </div>
          <div className="pattern-badge__row">
            <span className="pattern-badge__label">Match Score</span>
            <span className="pattern-badge__value" style={{ color: scoreColor(score) }}>
              {(score * 100).toFixed(1)}%
            </span>
          </div>
          {match.matched_fields && (
            <div className="pattern-badge__row">
              <span className="pattern-badge__label">Matched Fields</span>
              <span className="pattern-badge__value">
                {Array.isArray(match.matched_fields)
                  ? match.matched_fields.join(', ')
                  : match.matched_fields}
              </span>
            </div>
          )}
          {match.explanation && (
            <div className="pattern-badge__explanation">
              {match.explanation}
            </div>
          )}
          {match.chain_id && (
            <div className="pattern-badge__chain-link">
              Part of chain: {match.chain_id}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default memo(PatternMatchBadge);
