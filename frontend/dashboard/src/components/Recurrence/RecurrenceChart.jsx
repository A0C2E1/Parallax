/**
 * RecurrenceChart — D3 overlaid periodic view for a specific recurrence pattern.
 *
 * X axis: time offset within one period (e.g. 0–24h for daily).
 * Y axis: event count.
 * Multiple period instances rendered as semi-transparent lines.
 * Average/mean curve drawn as a bold line.
 * Peaks highlighted where activity consistently occurs.
 *
 * Fetches from: GET /api/v1/correlation/recurrence/{pattern_id}/data
 */

import { useEffect, useRef, useState, memo } from 'react';
import * as d3 from 'd3';
import { getRecurrenceData } from '../../api/correlation';
import './recurrence-chart.css';

const MARGIN = { top: 24, right: 12, bottom: 28, left: 36 };
const CHART_HEIGHT = 160;

const INSTANCE_COLOR = 'rgba(168, 85, 247, 0.18)';
const MEAN_COLOR = '#a855f7';
const PEAK_COLOR = 'rgba(168, 85, 247, 0.12)';

function formatOffsetLabel(seconds, periodSeconds) {
  if (periodSeconds <= 7200) {
    // ≤2h period — show minutes
    return `${Math.round(seconds / 60)}m`;
  }
  if (periodSeconds <= 172_800) {
    // ≤2 days — show hours
    const h = seconds / 3600;
    return `${h.toFixed(0)}h`;
  }
  // Longer — show days
  const d = seconds / 86_400;
  return `${d.toFixed(1)}d`;
}

function formatPeriodTitle(periodSeconds) {
  const hours = periodSeconds / 3600;
  if (Math.abs(hours - 24) < 2) return 'Daily';
  if (Math.abs(hours - 168) < 12) return 'Weekly';
  if (Math.abs(hours - 12) < 1.5) return '12-hour';
  if (hours < 1) return `${Math.round(periodSeconds / 60)}-minute`;
  if (hours < 48) return `${Math.round(hours)}-hour`;
  return `${Math.round(hours / 24)}-day`;
}

function RecurrenceChart({ patternId, periodSeconds }) {
  const containerRef = useRef(null);
  const svgRef = useRef(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [title, setTitle] = useState('');

  useEffect(() => {
    if (!patternId) return;
    let cancelled = false;

    async function load() {
      setLoading(true);
      setError(null);

      try {
        const data = await getRecurrenceData(patternId, { max_periods: 20 });
        if (cancelled) return;
        drawChart(data);
      } catch (err) {
        if (!cancelled) setError(err.message);
      }
      if (!cancelled) setLoading(false);
    }

    load();
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [patternId]);

  function drawChart(data) {
    const container = containerRef.current;
    const svg = d3.select(svgRef.current);
    if (!container) return;

    const width = container.clientWidth;
    const height = CHART_HEIGHT;

    svg.attr('width', width).attr('height', height);
    svg.selectAll('*').remove();

    const period = data.period_seconds || periodSeconds || 86_400;
    const instances = data.instances || [];
    const meanCurve = data.mean_curve || [];

    if (instances.length === 0 && meanCurve.length === 0) {
      svg.append('text')
        .attr('x', width / 2)
        .attr('y', height / 2)
        .attr('text-anchor', 'middle')
        .attr('fill', '#64748b')
        .attr('font-size', '11px')
        .text('No period data available');
      return;
    }

    const innerW = width - MARGIN.left - MARGIN.right;
    const innerH = height - MARGIN.top - MARGIN.bottom;

    // X scale: offset within period
    const xScale = d3.scaleLinear().domain([0, period]).range([0, innerW]);

    // Find global Y max across all instances + mean
    let yMax = 1;
    for (const inst of instances) {
      for (const pt of inst.points || []) {
        if (pt.event_count > yMax) yMax = pt.event_count;
      }
    }
    for (const pt of meanCurve) {
      if (pt.event_count > yMax) yMax = pt.event_count;
    }
    yMax = Math.ceil(yMax * 1.1);

    const yScale = d3.scaleLinear().domain([0, yMax]).range([innerH, 0]);

    const g = svg
      .append('g')
      .attr('transform', `translate(${MARGIN.left},${MARGIN.top})`);

    // --- Detect and highlight peaks in mean curve ---
    if (meanCurve.length > 2) {
      const meanMax = d3.max(meanCurve, (d) => d.event_count) || 1;
      const peakThreshold = meanMax * 0.7;
      let peakTime = null;

      for (const pt of meanCurve) {
        if (pt.event_count >= peakThreshold) {
          // Draw highlight band
          const bw = period / meanCurve.length;
          g.append('rect')
            .attr('x', xScale(pt.offset_seconds - bw / 2))
            .attr('y', 0)
            .attr('width', xScale(bw))
            .attr('height', innerH)
            .attr('fill', PEAK_COLOR)
            .attr('rx', 2);

          if (peakTime === null || pt.event_count > meanCurve.find((m) => m.offset_seconds === peakTime)?.event_count) {
            peakTime = pt.offset_seconds;
          }
        }
      }

      // Build title
      const periodLabel = formatPeriodTitle(period);
      if (peakTime != null) {
        const peakLabel = formatOffsetLabel(peakTime, period);
        setTitle(`${periodLabel} pattern — peak at ~${peakLabel}`);
      } else {
        setTitle(`${periodLabel} pattern`);
      }
    }

    // --- Instance lines (semi-transparent) ---
    const line = d3.line()
      .x((d) => xScale(d.offset_seconds))
      .y((d) => yScale(d.event_count))
      .curve(d3.curveBasis);

    for (const inst of instances) {
      const points = inst.points || [];
      if (points.length < 2) continue;

      g.append('path')
        .datum(points)
        .attr('d', line)
        .attr('fill', 'none')
        .attr('stroke', INSTANCE_COLOR)
        .attr('stroke-width', 1);
    }

    // --- Mean curve (bold) ---
    if (meanCurve.length >= 2) {
      g.append('path')
        .datum(meanCurve)
        .attr('d', line)
        .attr('fill', 'none')
        .attr('stroke', MEAN_COLOR)
        .attr('stroke-width', 2);
    }

    // --- X axis ---
    const tickCount = Math.min(Math.floor(innerW / 60), 8);
    const xAxis = d3.axisBottom(xScale)
      .ticks(tickCount)
      .tickFormat((d) => formatOffsetLabel(d, period));

    g.append('g')
      .attr('transform', `translate(0,${innerH})`)
      .call(xAxis)
      .selectAll('text')
      .attr('fill', '#64748b')
      .attr('font-size', '9px')
      .attr('font-family', "'JetBrains Mono', monospace");

    g.selectAll('.domain, .tick line').attr('stroke', '#1e2d3d');

    // --- Y axis ---
    const yAxis = d3.axisLeft(yScale)
      .ticks(4)
      .tickFormat(d3.format('d'));

    g.append('g')
      .call(yAxis)
      .selectAll('text')
      .attr('fill', '#64748b')
      .attr('font-size', '9px')
      .attr('font-family', "'JetBrains Mono', monospace");

    // --- Legend ---
    const legend = svg.append('g')
      .attr('transform', `translate(${MARGIN.left + 6}, 14)`);

    legend.append('line')
      .attr('x1', 0).attr('x2', 16)
      .attr('y1', 0).attr('y2', 0)
      .attr('stroke', INSTANCE_COLOR.replace('0.18', '0.5'))
      .attr('stroke-width', 1);

    legend.append('text')
      .attr('x', 20).attr('y', 0)
      .attr('dominant-baseline', 'central')
      .attr('fill', '#64748b')
      .attr('font-size', '9px')
      .text(`${instances.length} periods`);

    legend.append('line')
      .attr('x1', 80).attr('x2', 96)
      .attr('y1', 0).attr('y2', 0)
      .attr('stroke', MEAN_COLOR)
      .attr('stroke-width', 2);

    legend.append('text')
      .attr('x', 100).attr('y', 0)
      .attr('dominant-baseline', 'central')
      .attr('fill', '#64748b')
      .attr('font-size', '9px')
      .text('Mean');
  }

  if (loading) {
    return (
      <div className="recurrence-chart recurrence-chart--loading">
        <div className="recurrence-chart__spinner" />
        <span>Loading chart…</span>
      </div>
    );
  }

  if (error) {
    return (
      <div className="recurrence-chart recurrence-chart--error">
        Failed to load chart data: {error}
      </div>
    );
  }

  return (
    <div className="recurrence-chart">
      {title && <div className="recurrence-chart__title">{title}</div>}
      <div ref={containerRef} className="recurrence-chart__container">
        <svg ref={svgRef} />
      </div>
    </div>
  );
}

export default memo(RecurrenceChart);
