/**
 * TimelineView — D3-powered multi-row observation timeline.
 *
 * Horizontal axis = time, vertical rows = source types.
 * Supports brush selection, zoom, and hover tooltips.
 */

import { useEffect, useRef, useCallback } from 'react';
import * as d3 from 'd3';
import useStore from '../../store';
import {
  SOURCE_ROWS,
  groupObservationsBySource,
  computeObservationDensity,
  formatTimeLabel,
} from './timelineUtils';

const MARGIN = { top: 8, right: 16, bottom: 24, left: 60 };
const ROW_HEIGHT = 22;
const MARK_R = 2.5;

/** Tier colours for event window rectangles. */
const TIER_COLORS = {
  flash: 'rgba(239, 68, 68, 0.35)',
  priority: 'rgba(245, 158, 11, 0.25)',
  routine: 'rgba(59, 130, 246, 0.18)',
};

export default function TimelineView() {
  const svgRef = useRef(null);
  const containerRef = useRef(null);

  // Pull data from store (non-reactive — we drive D3 imperatively)
  const getData = useCallback(() => {
    const s = useStore.getState();
    return {
      observations: s.observations,
      events: s.events,
      timelineRange: s.timelineRange,
      replay: s.replay,
      utcTime: s.utcTime,
    };
  }, []);

  // ------------------------------------------------------------------
  // D3 initialisation + redraw
  // ------------------------------------------------------------------
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const ro = new ResizeObserver(() => draw());
    ro.observe(container);

    // Subscribe to store for imperative redraws
    const unsub = useStore.subscribe(() => draw());

    draw();

    return () => {
      ro.disconnect();
      unsub();
    };

    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function draw() {
    const container = containerRef.current;
    const svg = d3.select(svgRef.current);
    if (!container) return;

    const { observations, events, timelineRange, replay, utcTime } = getData();
    const width = container.clientWidth;
    const totalRows = SOURCE_ROWS.length;
    const height = MARGIN.top + totalRows * ROW_HEIGHT + MARGIN.bottom;

    svg.attr('width', width).attr('height', height);

    const innerW = width - MARGIN.left - MARGIN.right;
    const innerH = totalRows * ROW_HEIGHT;

    // Scales
    const xScale = d3
      .scaleTime()
      .domain([timelineRange.start, timelineRange.end])
      .range([0, innerW]);

    const yScale = d3
      .scaleBand()
      .domain(SOURCE_ROWS.map((r) => r.key))
      .range([0, innerH])
      .padding(0.15);

    // Clear previous render
    svg.selectAll('*').remove();

    const g = svg
      .append('g')
      .attr('transform', `translate(${MARGIN.left},${MARGIN.top})`);

    // --- Density area (background) ---
    const density = computeObservationDensity(observations, timelineRange, Math.min(innerW, 300));
    const maxCount = d3.max(density, (d) => d.count) || 1;
    const areaY = d3.scaleLinear().domain([0, maxCount]).range([innerH, innerH - 30]);

    const area = d3
      .area()
      .x((d) => xScale(d.time))
      .y0(innerH)
      .y1((d) => areaY(d.count))
      .curve(d3.curveBasis);

    g.append('path')
      .datum(density)
      .attr('d', area)
      .attr('fill', 'rgba(59, 130, 246, 0.08)')
      .attr('stroke', 'none');

    // --- Row backgrounds + labels ---
    SOURCE_ROWS.forEach((row) => {
      const y = yScale(row.key);
      const h = yScale.bandwidth();

      // Alternating row background
      g.append('rect')
        .attr('x', -MARGIN.left)
        .attr('y', y)
        .attr('width', width)
        .attr('height', h)
        .attr('fill', SOURCE_ROWS.indexOf(row) % 2 === 0 ? 'rgba(255,255,255,0.02)' : 'none');

      // Row label
      g.append('text')
        .attr('x', -8)
        .attr('y', y + h / 2)
        .attr('text-anchor', 'end')
        .attr('dominant-baseline', 'central')
        .attr('fill', '#64748b')
        .attr('font-size', '10px')
        .attr('font-family', "'JetBrains Mono', monospace")
        .text(row.label);
    });

    // --- Candidate event windows ---
    for (const evt of events) {
      const ws = new Date(evt.time_window_start);
      const we = new Date(evt.time_window_end);
      if (we < timelineRange.start || ws > timelineRange.end) continue;

      const x1 = Math.max(xScale(ws), 0);
      const x2 = Math.min(xScale(we), innerW);

      g.append('rect')
        .attr('x', x1)
        .attr('y', 0)
        .attr('width', Math.max(x2 - x1, 2))
        .attr('height', innerH)
        .attr('fill', TIER_COLORS[evt.alert_tier] || TIER_COLORS.routine)
        .attr('rx', 2)
        .style('cursor', 'pointer')
        .on('click', () => {
          useStore.getState().setSelectedEvent({ ...evt, _type: 'event' });
        });
    }

    // --- Observation marks ---
    const groups = groupObservationsBySource(observations);

    for (const [sourceType, obs] of groups) {
      const rowDef = SOURCE_ROWS.find((r) => r.key === sourceType);
      if (!rowDef) continue;

      const y = yScale(sourceType);
      const h = yScale.bandwidth();
      const cy = y + h / 2;

      for (const o of obs) {
        const t = new Date(o.timestamp_start);
        if (t < timelineRange.start || t > timelineRange.end) continue;

        g.append('circle')
          .attr('cx', xScale(t))
          .attr('cy', cy)
          .attr('r', MARK_R)
          .attr('fill', rowDef.color)
          .attr('opacity', 0.7);
      }
    }

    // --- X axis ---
    const spanHours =
      (timelineRange.end.getTime() - timelineRange.start.getTime()) / 3_600_000;

    const xAxis = d3
      .axisBottom(xScale)
      .ticks(Math.min(Math.floor(innerW / 100), 12))
      .tickFormat((d) => formatTimeLabel(d, spanHours));

    g.append('g')
      .attr('transform', `translate(0,${innerH})`)
      .call(xAxis)
      .selectAll('text')
      .attr('fill', '#64748b')
      .attr('font-size', '10px');

    g.selectAll('.domain, .tick line').attr('stroke', '#1e2d3d');

    // --- Current time / replay cursor ---
    const cursorTime = replay.active && replay.currentTime
      ? replay.currentTime
      : utcTime;
    const cx = xScale(cursorTime);

    if (cx >= 0 && cx <= innerW) {
      g.append('line')
        .attr('x1', cx)
        .attr('x2', cx)
        .attr('y1', 0)
        .attr('y2', innerH)
        .attr('stroke', replay.active ? '#e2e8f0' : '#06b6d4')
        .attr('stroke-width', 1)
        .attr('stroke-dasharray', replay.active ? 'none' : '4 3')
        .attr('opacity', 0.8);
    }

    // --- Brush ---
    const brush = d3
      .brushX()
      .extent([
        [0, 0],
        [innerW, innerH],
      ])
      .on('end', (event) => {
        if (!event.selection) return;
        const [x0, x1] = event.selection;
        const t0 = xScale.invert(x0);
        const t1 = xScale.invert(x1);
        useStore.getState().setTimelineRange(t0, t1);
        // Clear brush visual after selection
        g.select('.brush').call(brush.move, null);
      });

    g.append('g')
      .attr('class', 'brush')
      .call(brush)
      .selectAll('rect')
      .attr('fill', 'rgba(59, 130, 246, 0.12)')
      .attr('stroke', 'rgba(59, 130, 246, 0.3)');
  }

  return (
    <div ref={containerRef} className="timeline-view">
      <svg ref={svgRef} />
    </div>
  );
}
