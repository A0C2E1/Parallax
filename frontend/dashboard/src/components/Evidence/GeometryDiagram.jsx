/**
 * GeometryDiagram — explanatory SVG showing ISS-to-ground viewing geometry.
 *
 * Renders: curved Earth surface, event location, ISS position at the correct
 * relative angle, slant-range line, elevation-angle arc, and sun indicator.
 *
 * 300×200 px. All proportions are approximate — this is a diagram, not a
 * precise simulation.
 */

import { memo } from 'react';

const W = 300;
const H = 200;

// Layout constants
const EARTH_CY = H + 140;          // centre of Earth circle (below viewport)
const EARTH_R = 200;                // visual Earth radius
const SURFACE_Y = EARTH_CY - EARTH_R; // top of Earth arc ≈ y=140
const EVENT_X = W / 2;
const EVENT_Y = SURFACE_Y;

const GeometryDiagram = memo(function GeometryDiagram({ geometry }) {
  if (!geometry) return null;

  const {
    elevation_angle_deg = 0,
    slant_range_km = 0,
    iss_alt_km = 420,
    solar_elevation_deg = 0,
    observability_score = 0,
  } = geometry;

  // ISS position: place above event, angled by elevation
  const elevRad = (Math.max(10, Math.min(80, elevation_angle_deg)) * Math.PI) / 180;
  const issVisualDist = 60 + Math.min(iss_alt_km / 420, 1.5) * 40; // 60–100 px above surface
  const issX = EVENT_X - Math.cos(elevRad) * issVisualDist * 0.6;
  const issY = EVENT_Y - issVisualDist;

  // Sun indicator position
  const sunAngle = ((solar_elevation_deg + 90) * Math.PI) / 180;
  const sunDist = 80;
  const sunX = W - 40;
  const sunY = Math.max(15, SURFACE_Y - Math.sin(sunAngle) * sunDist);

  // Elevation angle arc
  const arcR = 30;
  const arcStartX = EVENT_X;
  const arcStartY = EVENT_Y - arcR;
  const arcEndX = EVENT_X + Math.cos(Math.PI / 2 - elevRad) * arcR;
  const arcEndY = EVENT_Y - Math.sin(Math.PI / 2 - elevRad) * arcR;

  // Observability score colour
  const obsColor =
    observability_score >= 0.7
      ? '#22c55e'
      : observability_score >= 0.4
        ? '#f59e0b'
        : '#ef4444';

  // Earth arc path
  const earthArcStart = { x: 0, y: SURFACE_Y + 10 };
  const earthArcEnd = { x: W, y: SURFACE_Y + 10 };

  return (
    <svg
      width={W}
      height={H}
      viewBox={`0 0 ${W} ${H}`}
      className="geometry-diagram"
      style={{ background: 'var(--bg-primary)', borderRadius: 6 }}
    >
      {/* Earth surface arc */}
      <path
        d={`M ${earthArcStart.x},${earthArcStart.y}
            Q ${W / 2},${SURFACE_Y - 5} ${earthArcEnd.x},${earthArcEnd.y}
            L ${W},${H} L 0,${H} Z`}
        fill="#111827"
        stroke="#1e2d3d"
        strokeWidth="1"
      />

      {/* Ground surface label */}
      <text x={W - 8} y={SURFACE_Y + 24} textAnchor="end" fill="#64748b" fontSize="9" fontFamily="'JetBrains Mono', monospace">
        GROUND
      </text>

      {/* Slant range line (ISS → Event) */}
      <line
        x1={issX}
        y1={issY}
        x2={EVENT_X}
        y2={EVENT_Y}
        stroke="#06b6d4"
        strokeWidth="1"
        strokeDasharray="4 3"
        opacity="0.7"
      />

      {/* Slant range label */}
      <text
        x={(issX + EVENT_X) / 2 - 10}
        y={(issY + EVENT_Y) / 2 - 6}
        fill="#06b6d4"
        fontSize="9"
        fontFamily="'JetBrains Mono', monospace"
      >
        {Math.round(slant_range_km)} km
      </text>

      {/* Elevation angle arc */}
      <path
        d={`M ${arcStartX},${arcStartY} A ${arcR},${arcR} 0 0 1 ${arcEndX},${arcEndY}`}
        fill="none"
        stroke="#94a3b8"
        strokeWidth="1"
        opacity="0.6"
      />
      <text
        x={EVENT_X + 8}
        y={EVENT_Y - arcR - 4}
        fill="#94a3b8"
        fontSize="9"
        fontFamily="'JetBrains Mono', monospace"
      >
        {Math.round(elevation_angle_deg)}°
      </text>

      {/* Event location (red dot) */}
      <circle cx={EVENT_X} cy={EVENT_Y} r={5} fill="#ef4444" stroke="#0a0e17" strokeWidth="1.5" />
      <text x={EVENT_X + 10} y={EVENT_Y + 4} fill="#ef4444" fontSize="9" fontWeight="600">
        EVENT
      </text>

      {/* ISS position (cyan dot) */}
      <circle cx={issX} cy={issY} r={6} fill="#06b6d4" stroke="rgba(6,182,212,0.3)" strokeWidth="3" />
      <text x={issX + 12} y={issY + 4} fill="#06b6d4" fontSize="9" fontWeight="600" fontFamily="'JetBrains Mono', monospace">
        ISS ({Math.round(iss_alt_km)} km)
      </text>

      {/* Sun indicator */}
      <circle cx={sunX} cy={sunY} r={8} fill="#facc15" opacity={solar_elevation_deg > 0 ? 0.8 : 0.2} />
      {/* Sun rays */}
      {solar_elevation_deg > 0 &&
        [0, 45, 90, 135, 180, 225, 270, 315].map((a) => {
          const r1 = 10;
          const r2 = 14;
          const rad = (a * Math.PI) / 180;
          return (
            <line
              key={a}
              x1={sunX + Math.cos(rad) * r1}
              y1={sunY + Math.sin(rad) * r1}
              x2={sunX + Math.cos(rad) * r2}
              y2={sunY + Math.sin(rad) * r2}
              stroke="#facc15"
              strokeWidth="1"
              opacity="0.5"
            />
          );
        })}
      <text x={sunX} y={sunY + 20} textAnchor="middle" fill="#facc15" fontSize="8" opacity="0.7">
        {solar_elevation_deg > 0 ? 'DAY' : 'NIGHT'}
      </text>

      {/* Observability score bar */}
      <rect x={12} y={12} width={60} height={6} rx={3} fill="#1e2d3d" />
      <rect x={12} y={12} width={60 * Math.max(0, Math.min(1, observability_score))} height={6} rx={3} fill={obsColor} />
      <text x={78} y={17} fill={obsColor} fontSize="9" fontFamily="'JetBrains Mono', monospace" fontWeight="600">
        {(observability_score * 100).toFixed(0)}%
      </text>
    </svg>
  );
});

export default GeometryDiagram;
