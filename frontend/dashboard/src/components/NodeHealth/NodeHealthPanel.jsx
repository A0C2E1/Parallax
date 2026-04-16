/**
 * NodeHealthPanel — modal overlay showing cluster node status and source health.
 */

import { useEffect, useState } from 'react';
import { X, Server } from 'lucide-react';
import { getNodes, getSweeps } from '../../api/client';
import NodeCard from './NodeCard';
import SourceHealth from './SourceHealth';
import './nodehealth.css';

export default function NodeHealthPanel({ onClose }) {
  const [nodes, setNodes] = useState([]);
  const [sweep, setSweep] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const [nodesData, sweepsData] = await Promise.all([
          getNodes(),
          getSweeps(1),
        ]);
        if (cancelled) return;
        setNodes(nodesData);
        setSweep(sweepsData[0] || null);
      } catch (err) {
        console.error('Failed to load health data:', err);
      }
      setLoading(false);
    }

    load();
    return () => { cancelled = true; };
  }, []);

  // Close on Escape
  useEffect(() => {
    const handleKey = (e) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [onClose]);

  // Sort: online first, then degraded, then offline
  const ORDER = { online: 0, degraded: 1, offline: 2 };
  const sorted = [...nodes].sort(
    (a, b) =>
      (ORDER[a.health_status] ?? 3) - (ORDER[b.health_status] ?? 3),
  );

  const onlineCount = nodes.filter((n) => n.health_status === 'online').length;

  return (
    <div className="health-overlay fade-in" onClick={onClose}>
      <div
        className="health-panel slide-in-right"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <header className="health-panel__header">
          <div className="health-panel__title">
            <Server size={16} />
            <span>Cluster Status</span>
            <span className="health-panel__count">
              {onlineCount}/{nodes.length} online
            </span>
          </div>
          <button className="health-panel__close" onClick={onClose}>
            <X size={16} />
          </button>
        </header>

        <div className="health-panel__body">
          {loading ? (
            <div className="health-panel__loading">Loading…</div>
          ) : (
            <>
              {/* Node grid */}
              <section className="health-panel__section">
                <h3 className="health-panel__heading">Nodes</h3>
                <div className="health-panel__grid">
                  {sorted.map((node) => (
                    <NodeCard key={node.node_id} node={node} />
                  ))}
                </div>
              </section>

              {/* Source health */}
              <section className="health-panel__section">
                <h3 className="health-panel__heading">API Sources — Last Sweep</h3>
                <SourceHealth sweep={sweep} />
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
