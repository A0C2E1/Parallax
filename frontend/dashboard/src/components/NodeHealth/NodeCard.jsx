/**
 * NodeCard — single cluster node status card.
 *
 * Shows health indicator, device type, roles, and last heartbeat.
 * Memoised to avoid feed-through re-renders.
 */

import { memo } from 'react';
import { formatDistanceToNow } from 'date-fns';
import clsx from 'clsx';
import './nodehealth.css';

const HEALTH_COLORS = {
  online: '#22c55e',
  degraded: '#f59e0b',
  offline: '#ef4444',
};

const DEVICE_LABELS = {
  pi5: 'Pi 5',
  pi500: 'Pi 500',
  esp32s3: 'ESP32-S3',
  flipper_zero: 'Flipper',
};

const NodeCard = memo(function NodeCard({ node }) {
  const health = node.health_status || 'offline';
  const color = HEALTH_COLORS[health] || HEALTH_COLORS.offline;
  const deviceLabel = DEVICE_LABELS[node.device_type] || node.device_type;

  let heartbeat = '—';
  try {
    if (node.last_heartbeat) {
      heartbeat = formatDistanceToNow(new Date(node.last_heartbeat), {
        addSuffix: true,
      });
    }
  } catch { /* ignore */ }

  return (
    <div className={clsx('node-card', `node-card--${health}`)}>
      {/* Status dot */}
      <div className="node-card__status">
        <span className="node-card__dot" style={{ background: color }} />
      </div>

      {/* Info */}
      <div className="node-card__info">
        <div className="node-card__name">{node.node_id}</div>

        <div className="node-card__meta">
          <span className="node-card__device">{deviceLabel}</span>
          {node.software_version && (
            <span className="node-card__version">v{node.software_version}</span>
          )}
        </div>

        {/* Roles */}
        <div className="node-card__roles">
          {(node.role || []).map((r) => (
            <span key={r} className="node-card__role">{r}</span>
          ))}
        </div>

        {/* Heartbeat */}
        <div className="node-card__heartbeat">
          Last heartbeat: <span>{heartbeat}</span>
        </div>
      </div>
    </div>
  );
});

export default NodeCard;
