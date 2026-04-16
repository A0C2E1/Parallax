/**
 * ConfidenceRing — circular SVG confidence indicator.
 *
 * 60×60 px ring that fills proportionally to the score. Colour shifts
 * from red (<0.4) → yellow (0.4–0.7) → green (>0.7).
 */

import { memo } from 'react';

const SIZE = 60;
const STROKE = 5;
const RADIUS = (SIZE - STROKE) / 2;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

function scoreColor(score) {
  if (score >= 0.7) return '#22c55e';
  if (score >= 0.4) return '#f59e0b';
  return '#ef4444';
}

const ConfidenceRing = memo(function ConfidenceRing({ score = 0 }) {
  const clamped = Math.max(0, Math.min(1, score));
  const pct = Math.round(clamped * 100);
  const offset = CIRCUMFERENCE * (1 - clamped);
  const color = scoreColor(clamped);

  return (
    <svg
      width={SIZE}
      height={SIZE}
      viewBox={`0 0 ${SIZE} ${SIZE}`}
      className="confidence-ring"
    >
      {/* Track */}
      <circle
        cx={SIZE / 2}
        cy={SIZE / 2}
        r={RADIUS}
        fill="none"
        stroke="#1e2d3d"
        strokeWidth={STROKE}
      />

      {/* Fill arc */}
      <circle
        cx={SIZE / 2}
        cy={SIZE / 2}
        r={RADIUS}
        fill="none"
        stroke={color}
        strokeWidth={STROKE}
        strokeDasharray={CIRCUMFERENCE}
        strokeDashoffset={offset}
        strokeLinecap="round"
        transform={`rotate(-90 ${SIZE / 2} ${SIZE / 2})`}
        style={{ transition: 'stroke-dashoffset 0.4s ease' }}
      />

      {/* Percentage label */}
      <text
        x={SIZE / 2}
        y={SIZE / 2}
        textAnchor="middle"
        dominantBaseline="central"
        fill={color}
        fontSize="14"
        fontWeight="600"
        fontFamily="'JetBrains Mono', monospace"
      >
        {pct}%
      </text>
    </svg>
  );
});

export default ConfidenceRing;
