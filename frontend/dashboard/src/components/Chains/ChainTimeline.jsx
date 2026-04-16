/**
 * ChainTimeline — horizontal timeline visualizing event chain links.
 *
 * Reads left-to-right showing linked events across domains with timing gaps
 * proportionally represented. Displays chain metadata (template, confidence,
 * duration, spatial coherence) above the timeline.
 *
 * Fetches from: GET /api/v1/correlation/chains
 */

import { useState, useEffect, useMemo, useCallback, memo } from 'react';
import { Link2, Clock, Target, ChevronRight } from 'lucide-react';
import { format, formatDistanceStrict } from 'date-fns';
import clsx from 'clsx';
import { fetchJSON } from '../../api/client';
import useStore from '../../store';
import './chain-timeline.css';

const POLL_MS = 30_000;

const DOMAIN_COLORS = {
  conflict: '#ef4444',
  thermal: '#f97316',
  orbital: '#a855f7',
  flights: '#06b6d4',
  maritime: '#3b82f6',
  radiation: '#eab308',
  gps_jamming: '#ec4899',
  csi: '#14b8a6',
  rf: '#8b5cf6',
  historical: '#6b7280',
};

function confidenceColor(confidence) {
  if (confidence >= 0.7) return 'var(--score-high, #22c55e)';
  if (confidence >= 0.4) return 'var(--score-medium, #f59e0b)';
  return 'var(--score-low, #ef4444)';
}

function formatDuration(ms) {
  if (ms < 1000) return `${ms}ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)}s`;
  if (ms < 3_600_000) return `${(ms / 60_000).toFixed(1)}m`;
  return `${(ms / 3_600_000).toFixed(1)}h`;
}

function ChainTimeline({ chainId }) {
  const selectedEvent = useStore((s) => s.selectedEvent);
  const [chains, setChains] = useState([]);
  const [loading, setLoading] = useState(true);
  const [hoveredLink, setHoveredLink] = useState(null);

  useEffect(() => {
    let cancelled = false;

    async function poll() {
      try {
        const data = await fetchJSON('/correlation/chains', {
          event_id: selectedEvent?.event_id,
          chain_id: chainId,
        });
        if (cancelled) return;
        setChains(Array.isArray(data) ? data : data.chains || []);
      } catch (err) {
        console.error('Failed to fetch chains:', err);
      }
      if (!cancelled) setLoading(false);
    }

    poll();
    const id = setInterval(poll, POLL_MS);
    return () => { cancelled = true; clearInterval(id); };
  }, [selectedEvent?.event_id, chainId]);

  const activeChain = useMemo(() => {
    if (chainId) return chains.find((c) => c.chain_id === chainId) || chains[0];
    return chains[0];
  }, [chains, chainId]);

  if (loading) {
    return (
      <div className="chain-timeline chain-timeline--loading">
        <div className="chain-timeline__spinner" />
        <span className="chain-timeline__label">Loading chain data…</span>
      </div>
    );
  }

  if (!activeChain || !activeChain.links?.length) {
    return null;
  }

  const links = activeChain.links;
  const timestamps = links.map((l) => new Date(l.timestamp).getTime());
  const minT = Math.min(...timestamps);
  const maxT = Math.max(...timestamps);
  const totalDuration = maxT - minT;

  return (
    <div className="chain-timeline">
      {/* Chain metadata */}
      <div className="chain-timeline__meta">
        <div className="chain-timeline__meta-row">
          <Link2 size={14} />
          <span className="chain-timeline__template">
            {activeChain.template_name || 'Unnamed Pattern'}
          </span>
          <span
            className="chain-timeline__confidence"
            style={{ color: confidenceColor(activeChain.confidence) }}
          >
            {(activeChain.confidence * 100).toFixed(0)}%
          </span>
        </div>
        <div className="chain-timeline__meta-row chain-timeline__meta-row--secondary">
          <Clock size={12} />
          <span>{formatDuration(totalDuration)}</span>
          {activeChain.spatial_coherence != null && (
            <>
              <Target size={12} />
              <span
                className={clsx('chain-timeline__coherence', {
                  'chain-timeline__coherence--high': activeChain.spatial_coherence >= 0.7,
                  'chain-timeline__coherence--medium': activeChain.spatial_coherence >= 0.4 && activeChain.spatial_coherence < 0.7,
                  'chain-timeline__coherence--low': activeChain.spatial_coherence < 0.4,
                })}
              >
                Spatial: {(activeChain.spatial_coherence * 100).toFixed(0)}%
              </span>
            </>
          )}
          <span className="chain-timeline__link-count">
            {links.length} links
          </span>
        </div>
      </div>

      {/* Horizontal timeline */}
      <div className="chain-timeline__track">
        {links.map((link, i) => {
          const t = new Date(link.timestamp).getTime();
          const position = totalDuration > 0 ? ((t - minT) / totalDuration) * 100 : (i / (links.length - 1 || 1)) * 100;
          const prevT = i > 0 ? new Date(links[i - 1].timestamp).getTime() : null;
          const delay = prevT != null ? t - prevT : null;
          const domainColor = DOMAIN_COLORS[link.domain] || '#6b7280';
          const isHovered = hoveredLink === i;

          return (
            <div key={link.link_id || i} className="chain-timeline__node-group">
              {/* Connector line to previous */}
              {i > 0 && (
                <div
                  className="chain-timeline__connector"
                  style={{
                    left: `${totalDuration > 0 ? ((new Date(links[i - 1].timestamp).getTime() - minT) / totalDuration) * 100 : ((i - 1) / (links.length - 1)) * 100}%`,
                    width: `${totalDuration > 0 ? ((t - new Date(links[i - 1].timestamp).getTime()) / totalDuration) * 100 : (1 / (links.length - 1)) * 100}%`,
                    borderColor: confidenceColor(link.confidence ?? activeChain.confidence),
                  }}
                >
                  <ChevronRight size={10} className="chain-timeline__arrow" />
                </div>
              )}

              {/* Above: timestamp + delay */}
              <div
                className="chain-timeline__above"
                style={{ left: `${position}%` }}
              >
                <span className="chain-timeline__time">
                  {format(new Date(link.timestamp), 'HH:mm:ss')}
                </span>
                {delay != null && (
                  <span className="chain-timeline__delay">
                    +{formatDuration(delay)}
                  </span>
                )}
              </div>

              {/* Dot */}
              <div
                className={clsx('chain-timeline__dot', { 'chain-timeline__dot--active': isHovered })}
                style={{
                  left: `${position}%`,
                  backgroundColor: domainColor,
                  boxShadow: isHovered ? `0 0 8px ${domainColor}` : 'none',
                }}
                onMouseEnter={() => setHoveredLink(i)}
                onMouseLeave={() => setHoveredLink(null)}
              />

              {/* Below: domain + event type */}
              <div
                className="chain-timeline__below"
                style={{ left: `${position}%` }}
              >
                <span className="chain-timeline__domain" style={{ color: domainColor }}>
                  {link.domain}
                </span>
                <span className="chain-timeline__event-type">
                  {link.event_type || link.type}
                </span>
              </div>

              {/* Hover tooltip */}
              {isHovered && (
                <div
                  className="chain-timeline__tooltip panel panel--elevated"
                  style={{ left: `${position}%` }}
                >
                  <div className="chain-timeline__tooltip-row">
                    <strong>Domain:</strong> {link.domain}
                  </div>
                  <div className="chain-timeline__tooltip-row">
                    <strong>Type:</strong> {link.event_type || link.type}
                  </div>
                  <div className="chain-timeline__tooltip-row">
                    <strong>Time:</strong> {format(new Date(link.timestamp), 'yyyy-MM-dd HH:mm:ss')}
                  </div>
                  {link.confidence != null && (
                    <div className="chain-timeline__tooltip-row">
                      <strong>Confidence:</strong>{' '}
                      <span style={{ color: confidenceColor(link.confidence) }}>
                        {(link.confidence * 100).toFixed(0)}%
                      </span>
                    </div>
                  )}
                  {link.location && (
                    <div className="chain-timeline__tooltip-row">
                      <strong>Location:</strong> {link.location.lat?.toFixed(4)}, {link.location.lon?.toFixed(4)}
                    </div>
                  )}
                  {link.details && (
                    <div className="chain-timeline__tooltip-row">
                      <strong>Details:</strong> {link.details}
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })}

        {/* Track baseline */}
        <div className="chain-timeline__baseline" />
      </div>

      {/* Chain flow summary */}
      <div className="chain-timeline__flow">
        {links.map((link, i) => (
          <span key={i} className="chain-timeline__flow-item">
            <span style={{ color: DOMAIN_COLORS[link.domain] || '#6b7280' }}>
              {link.domain}
            </span>
            {i < links.length - 1 && (
              <ChevronRight size={12} className="chain-timeline__flow-arrow" />
            )}
          </span>
        ))}
      </div>
    </div>
  );
}

export default memo(ChainTimeline);
