/**
 * RecurrenceMarkers — overlay on the main D3 timeline showing repeating-arrow
 * indicators at detected periodic intervals.
 *
 * Rendered as an SVG layer appended below the main timeline chart.
 * Color: purple for strong patterns, faded for weak.
 * Hover shows pattern details in a tooltip.
 *
 * Fetches from: GET /api/v1/correlation/recurrence
 */

import { useEffect, useRef, useState, useCallback, memo } from 'react';
import * as d3 from 'd3';
import useStore from '../../store';
import { getRecurrencePatterns } from '../../api/correlation';
import './recurrence-markers.css';

const MARKER_HEIGHT = 20;
const MARGIN_LEFT = 60;
const MARGIN_RIGHT = 16;
const POLL_MS = 60_000;

const STRONG_COLOR = '#a855f7';
const WEAK_COLOR = 'rgba(168, 85, 247, 0.3)';

function markerColor(strength) {
  if (strength >= 0.7) return STRONG_COLOR;
  if (strength >= 0.4) return 'rgba(168, 85, 247, 0.6)';
  return WEAK_COLOR;
}

function formatPeriodShort(seconds) {
  if (seconds == null) return '';
  const h = seconds / 3600;
  if (h < 1) return `${Math.round(seconds / 60)}m`;
  if (Math.abs(h - 24) < 2) return '24h';
  if (Math.abs(h - 168) < 12) return '7d';
  if (h < 48) return `${Math.round(h)}h`;
  return `${Math.round(h / 24)}d`;
}

function RecurrenceMarkers() {
  const containerRef = useRef(null);
  const svgRef = useRef(null);
  const [patterns, setPatterns] = useState([]);
  const [tooltip, setTooltip] = useState(null);

  // Fetch recurrence data
  useEffect(() => {
    let cancelled = false;

    async function poll() {
      try {
        const data = await getRecurrencePatterns({ min_strength: 0.25 });
        if (cancelled) return;
        const items = Array.isArray(data) ? data : data.patterns || [];
        setPatterns(items);
      } catch {
        // Silently ignore — markers are supplementary
      }
    }

    poll();
    const id = setInterval(poll, POLL_MS);
    return () => { cancelled = true; clearInterval(id); };
  }, []);

  // Draw markers imperatively via D3, synced with store
  const draw = useCallback(() => {
    const container = containerRef.current;
    const svg = d3.select(svgRef.current);
    if (!container || patterns.length === 0) {
      svg.selectAll('*').remove();
      return;
    }

    const { timelineRange } = useStore.getState();
    const width = container.clientWidth;
    const innerW = width - MARGIN_LEFT - MARGIN_RIGHT;

    const rowCount = patterns.length;
    const height = Math.max(rowCount * MARKER_HEIGHT, MARKER_HEIGHT);

    svg.attr('width', width).attr('height', height);
    svg.selectAll('*').remove();

    const xScale = d3.scaleTime()
      .domain([timelineRange.start, timelineRange.end])
      .range([0, innerW]);

    const g = svg.append('g')
      .attr('transform', `translate(${MARGIN_LEFT}, 0)`);

    const spanMs = timelineRange.end.getTime() - timelineRange.start.getTime();

    patterns.forEach((p, rowIndex) => {
      const periodMs = (p.period_seconds || 86_400) * 1000;
      const strength = p.autocorrelation_strength ?? 0.5;
      const color = markerColor(strength);
      const y = rowIndex * MARKER_HEIGHT + MARKER_HEIGHT / 2;

      // Draw a faint horizontal line for this pattern's row
      g.append('line')
        .attr('x1', 0)
        .attr('x2', innerW)
        .attr('y1', y)
        .attr('y2', y)
        .attr('stroke', 'rgba(168, 85, 247, 0.06)')
        .attr('stroke-width', 1);

      // Place repeating arrow markers at each period boundary
      const startMs = timelineRange.start.getTime();
      const endMs = timelineRange.end.getTime();

      // Determine first marker position within the visible range
      let firstOccurrence = startMs;
      if (p.first_occurrence) {
        const foMs = new Date(p.first_occurrence).getTime();
        // Shift to first visible occurrence
        if (foMs < startMs) {
          const periodsToSkip = Math.ceil((startMs - foMs) / periodMs);
          firstOccurrence = foMs + periodsToSkip * periodMs;
        } else {
          firstOccurrence = foMs;
        }
      }

      let t = firstOccurrence;
      let markerCount = 0;
      const maxMarkers = Math.ceil(spanMs / periodMs) + 1;

      while (t <= endMs && markerCount < maxMarkers && markerCount < 200) {
        const x = xScale(new Date(t));

        if (x >= 0 && x <= innerW) {
          // Arrow path (small right-pointing repeat arrow)
          const arrowGroup = g.append('g')
            .attr('transform', `translate(${x}, ${y})`)
            .style('cursor', 'pointer');

          // Repeat arrow icon (simplified)
          arrowGroup.append('path')
            .attr('d', 'M-5,-4 L0,-4 L0,-6 L4,0 L0,6 L0,4 L-5,4 Z')
            .attr('fill', color)
            .attr('opacity', Math.max(0.3, strength));

          // Hover events
          arrowGroup
            .on('mouseenter', (event) => {
              const rect = container.getBoundingClientRect();
              setTooltip({
                x: event.clientX - rect.left,
                y: event.clientY - rect.top - 28,
                pattern: p,
              });
            })
            .on('mouseleave', () => {
              setTooltip(null);
            });
        }

        t += periodMs;
        markerCount++;
      }

      // Period label on the left
      g.append('text')
        .attr('x', -6)
        .attr('y', y)
        .attr('text-anchor', 'end')
        .attr('dominant-baseline', 'central')
        .attr('fill', color)
        .attr('font-size', '8px')
        .attr('font-family', "'JetBrains Mono', monospace")
        .attr('opacity', 0.8)
        .text(formatPeriodShort(p.period_seconds));
    });
  }, [patterns]);

  // Redraw on store changes and resize
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const ro = new ResizeObserver(() => draw());
    ro.observe(container);

    const unsub = useStore.subscribe(() => draw());
    draw();

    return () => {
      ro.disconnect();
      unsub();
    };
  }, [draw]);

  if (patterns.length === 0) return null;

  return (
    <div ref={containerRef} className="recurrence-markers">
      <svg ref={svgRef} />

      {/* Hover tooltip */}
      {tooltip && (
        <div
          className="recurrence-markers__tooltip panel panel--elevated"
          style={{ left: tooltip.x, top: tooltip.y }}
        >
          <div className="recurrence-markers__tip-row">
            <strong>Region:</strong>{' '}
            {tooltip.pattern.region_label ||
              tooltip.pattern.region_id ||
              '—'}
          </div>
          <div className="recurrence-markers__tip-row">
            <strong>Period:</strong>{' '}
            {formatPeriodShort(tooltip.pattern.period_seconds)}
          </div>
          <div className="recurrence-markers__tip-row">
            <strong>Strength:</strong>{' '}
            <span style={{ color: markerColor(tooltip.pattern.autocorrelation_strength ?? 0) }}>
              {((tooltip.pattern.autocorrelation_strength ?? 0) * 100).toFixed(0)}%
            </span>
          </div>
          <div className="recurrence-markers__tip-row">
            <strong>Events:</strong> {tooltip.pattern.event_count ?? 0}
          </div>
        </div>
      )}
    </div>
  );
}

export default memo(RecurrenceMarkers);
