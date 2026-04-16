/**
 * CSIStatusPanel — real-time CSI intelligence status per ESP32-S3 node.
 *
 * Compact mode: status dots (presence / motion / fingerprint) per node.
 * Expanded mode: detail cards with probability bars and sparklines.
 */

import { useEffect, useState } from 'react';
import { Wifi, ChevronDown, ChevronUp } from 'lucide-react';
import clsx from 'clsx';
import { getCSIStatus } from '../../api/csi';
import './csi.css';

const POLL_MS = 5_000;

export default function CSIStatusPanel() {
  const [nodes, setNodes] = useState({});
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    let cancelled = false;

    async function poll() {
      try {
        const data = await getCSIStatus();
        if (!cancelled) setNodes(data.nodes || {});
      } catch { /* ignore */ }
    }

    poll();
    const id = setInterval(poll, POLL_MS);
    return () => { cancelled = true; clearInterval(id); };
  }, []);

  const nodeIds = Object.keys(nodes).sort();
  if (nodeIds.length === 0) return null;

  return (
    <div className="csi-panel">
      <button className="csi-panel__header" onClick={() => setExpanded((e) => !e)}>
        <Wifi size={12} />
        <span>CSI Intelligence</span>
        <span className="csi-panel__count">{nodeIds.length} nodes</span>
        {expanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
      </button>

      {expanded ? (
        <div className="csi-panel__cards">
          {nodeIds.map((nid) => (
            <CSINodeCard key={nid} nodeId={nid} data={nodes[nid]} />
          ))}
        </div>
      ) : (
        <div className="csi-panel__compact">
          {nodeIds.map((nid) => (
            <CompactNode key={nid} nodeId={nid} data={nodes[nid]} />
          ))}
        </div>
      )}
    </div>
  );
}

/* ----- Compact row ----- */

function CompactNode({ nodeId, data }) {
  const pr = data?.presence || {};
  const mo = data?.motion_anomaly || {};
  const fp = data?.fingerprint || {};

  return (
    <div className="csi-compact">
      <span className="csi-compact__id">{nodeId.replace('esp32-csi-', 'CSI-')}</span>
      <span className={clsx('csi-dot', pr.present ? 'csi-dot--green' : 'csi-dot--gray')} title="Presence" />
      <span className={clsx('csi-dot', mo.is_anomalous ? 'csi-dot--red' : 'csi-dot--green')} title="Motion" />
      <span className={clsx('csi-dot', fp.environment_changed ? 'csi-dot--red' : 'csi-dot--green')} title="Fingerprint" />
    </div>
  );
}

/* ----- Full card ----- */

function CSINodeCard({ nodeId, data }) {
  const pr = data?.presence || {};
  const mo = data?.motion_anomaly || {};
  const fp = data?.fingerprint || {};

  return (
    <div className="csi-card">
      <div className="csi-card__header">
        <span className="csi-card__id">{nodeId.replace('esp32-csi-', 'CSI-')}</span>
        <span className={clsx('csi-card__conn', data ? 'csi-card__conn--ok' : 'csi-card__conn--err')} />
      </div>

      {/* Tier 1: Presence */}
      <div className="csi-tier">
        <span className="csi-tier__label">Presence</span>
        <span className={clsx('csi-pill', pr.present ? 'csi-pill--present' : 'csi-pill--absent')}>
          {pr.present ? 'PRESENT' : 'ABSENT'}
        </span>
        {pr.probability != null && (
          <div className="csi-bar-track">
            <div
              className="csi-bar-fill"
              style={{
                width: `${(pr.probability * 100).toFixed(0)}%`,
                background: pr.probability > 0.5 ? '#22c55e' : '#64748b',
              }}
            />
          </div>
        )}
      </div>

      {/* Tier 2: Motion */}
      {mo.available && (
        <div className="csi-tier">
          <span className="csi-tier__label">Motion</span>
          <span className={clsx('csi-pill', mo.is_anomalous ? 'csi-pill--anomaly' : 'csi-pill--normal')}>
            {mo.is_anomalous ? (mo.is_extreme ? 'EXTREME' : 'ANOMALY') : 'NORMAL'}
          </span>
          <span className="csi-tier__value">{mo.reconstruction_error?.toFixed(4)}</span>
        </div>
      )}

      {/* Tier 3: Fingerprint */}
      {fp.available && (
        <div className="csi-tier">
          <span className="csi-tier__label">Env</span>
          <span className={clsx('csi-pill', fp.environment_changed ? 'csi-pill--changed' : 'csi-pill--baseline')}>
            {fp.environment_changed ? 'CHANGED' : 'BASELINE'}
          </span>
          <span className="csi-tier__value">{fp.score?.toFixed(3)}</span>
        </div>
      )}
    </div>
  );
}
