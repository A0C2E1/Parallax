/**
 * ArchitectureNode — reusable SVG node for the system architecture diagram.
 *
 * Renders a rounded rectangle with label, sublabel, status dot, and count badge.
 * Supports hover tooltips, click navigation, and pulse animation on status change.
 */

import { useState } from 'react';

const STATUS_COLORS = {
  online: '#22c55e',
  active: '#06b6d4',
  degraded: '#f59e0b',
  offline: '#64748b',
  error: '#ef4444',
  future: '#334155',
};

export default function ArchitectureNode({
  label,
  sublabel,
  status = 'offline',
  count,
  x,
  y,
  width = 110,
  height = 52,
  color,
  onClick,
  tooltip,
}) {
  const [hovered, setHovered] = useState(false);

  const fill = color || STATUS_COLORS[status] || STATUS_COLORS.offline;
  const bgOpacity = status === 'future' ? 0.04 : hovered ? 0.18 : 0.1;
  const borderOpacity = hovered ? 0.7 : 0.35;
  const textColor = status === 'future' ? '#475569' : '#e2e8f0';
  const sublabelColor = status === 'future' ? '#334155' : '#94a3b8';
  const dotRadius = status === 'online' || status === 'active' ? 3.5 : 3;

  return (
    <g
      className="arch-node"
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onClick={onClick}
      style={{ cursor: onClick ? 'pointer' : 'default' }}
    >
      {/* Background */}
      <rect
        x={x}
        y={y}
        width={width}
        height={height}
        rx={5}
        ry={5}
        fill={fill}
        fillOpacity={bgOpacity}
        stroke={fill}
        strokeOpacity={borderOpacity}
        strokeWidth={1}
      />

      {/* Status dot */}
      <circle
        cx={x + 10}
        cy={y + 12}
        r={dotRadius}
        fill={fill}
      >
        {(status === 'online' || status === 'active') && (
          <animate
            attributeName="opacity"
            values="1;0.4;1"
            dur="2s"
            repeatCount="indefinite"
          />
        )}
      </circle>

      {/* Label */}
      <text
        x={x + 20}
        y={y + 15}
        fill={textColor}
        fontSize={10}
        fontFamily="'JetBrains Mono', monospace"
        fontWeight={600}
      >
        {label}
      </text>

      {/* Sublabel */}
      {sublabel && (
        <text
          x={x + 10}
          y={y + 30}
          fill={sublabelColor}
          fontSize={8}
          fontFamily="'JetBrains Mono', monospace"
        >
          {sublabel}
        </text>
      )}

      {/* Count badge */}
      {count != null && count !== '' && (
        <g>
          <rect
            x={x + width - 32}
            y={y + height - 18}
            width={26}
            height={13}
            rx={3}
            fill={fill}
            fillOpacity={0.2}
          />
          <text
            x={x + width - 19}
            y={y + height - 9}
            fill={fill}
            fontSize={8}
            fontFamily="'JetBrains Mono', monospace"
            fontWeight={600}
            textAnchor="middle"
          >
            {count}
          </text>
        </g>
      )}

      {/* Tooltip on hover */}
      {hovered && tooltip && (
        <g>
          <rect
            x={x + width / 2 - 80}
            y={y - 30}
            width={160}
            height={22}
            rx={4}
            fill="#0d1320"
            stroke="#1e2d3d"
            strokeWidth={1}
          />
          <text
            x={x + width / 2}
            y={y - 15}
            fill="#94a3b8"
            fontSize={9}
            fontFamily="'JetBrains Mono', monospace"
            textAnchor="middle"
          >
            {tooltip}
          </text>
        </g>
      )}
    </g>
  );
}
