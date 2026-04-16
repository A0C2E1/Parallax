/**
 * ArchiveBrowser — IPFS archival management panel.
 *
 * Sections: IPFS status bar, sweep archive table, replay archive cards,
 * and integrity verification. Fetches from /api/v1/archive/* endpoints.
 */

import { useState, useEffect, useCallback, memo } from 'react';
import {
  X, HardDrive, Database, Shield, Download, RotateCcw,
  Plus, CheckCircle2, XCircle, Loader2, Trash2, ChevronDown, ChevronUp,
} from 'lucide-react';
import { format, formatDistanceToNow } from 'date-fns';
import clsx from 'clsx';
import { fetchJSON, postJSON } from '../../api/client';
import CIDDisplay from './CIDDisplay';
import ArchiveCreateModal from './ArchiveCreateModal';
import './archive-browser.css';

const POLL_MS = 30_000;

// ---------------------------------------------------------------------------
// Sub-components
// ---------------------------------------------------------------------------

function StatusBar({ status }) {
  if (!status) return null;

  const pct = status.budget_usage_pct ?? 0;
  const barColor = pct > 80 ? '#ef4444' : pct > 50 ? '#f59e0b' : 'var(--accent-cyan)';

  return (
    <div className="ab__status">
      {/* Online/offline indicator */}
      <span className={clsx('ab__status-dot', status.available ? 'ab__status-dot--on' : 'ab__status-dot--off')} />
      <span className="ab__status-label">
        {status.available ? 'IPFS Online' : 'IPFS Offline'}
      </span>

      {status.available && (
        <>
          <span className="ab__status-peer" title="Peer ID">
            {status.peer_id || '—'}
          </span>

          {/* Storage bar */}
          <div className="ab__storage">
            <div className="ab__storage-track">
              <div
                className="ab__storage-fill"
                style={{ width: `${Math.min(pct, 100)}%`, background: barColor }}
              />
            </div>
            <span className="ab__storage-label">
              {status.repo_size_mb?.toFixed(0) ?? 0} MB / {status.budget_mb?.toFixed(0) ?? 0} MB
            </span>
          </div>

          <span className="ab__status-stat">
            {status.pinned_count ?? 0} pins
          </span>

          {status.archiver_stats && (
            <span className="ab__status-stat">
              {status.archiver_stats.archived ?? 0} archived,{' '}
              {status.archiver_stats.verified ?? 0} verified
            </span>
          )}
        </>
      )}
    </div>
  );
}

function SweepRow({ sweep, onVerify, onDownload, onRestore, verifying }) {
  return (
    <tr className="ab__sweep-row">
      <td className="ab__sweep-id" title={sweep.sweep_id}>
        {sweep.sweep_id?.slice(0, 24) || '—'}
      </td>
      <td className="ab__sweep-date">
        {sweep.started_at
          ? format(new Date(sweep.started_at), 'MM-dd HH:mm')
          : '—'}
      </td>
      <td className="ab__sweep-count">{sweep.observation_count ?? 0}</td>
      <td><CIDDisplay cid={sweep.cid} /></td>
      <td className="ab__sweep-actions">
        <button
          className="ab__action-btn"
          onClick={() => onVerify(sweep.cid)}
          disabled={verifying === sweep.cid}
          title="Verify integrity"
        >
          {verifying === sweep.cid ? <Loader2 size={10} className="spin" /> : <Shield size={10} />}
        </button>
        <button
          className="ab__action-btn"
          onClick={() => onDownload(sweep.cid)}
          title="Download"
        >
          <Download size={10} />
        </button>
        <button
          className="ab__action-btn"
          onClick={() => onRestore(sweep.cid)}
          title="Restore to DB"
        >
          <RotateCcw size={10} />
        </button>
      </td>
    </tr>
  );
}

function ReplayCard({ archive, onVerify, onDownload, onRestore, verifying }) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div className={clsx('ab__replay-card', expanded && 'ab__replay-card--expanded')}>
      <div className="ab__replay-header" onClick={() => setExpanded((v) => !v)}>
        <div className="ab__replay-info">
          <span className="ab__replay-desc">
            {archive.description || 'Replay Archive'}
          </span>
          <span className="ab__replay-range">
            {archive.time_start?.slice(0, 10) || '?'} — {archive.time_end?.slice(0, 10) || '?'}
          </span>
        </div>
        <div className="ab__replay-stats">
          <span>{archive.observation_count ?? 0} obs</span>
          <span>{archive.event_count ?? 0} events</span>
          {archive.historical_count > 0 && (
            <span>{archive.historical_count} hist</span>
          )}
        </div>
        <span className="ab__replay-chevron">
          {expanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
        </span>
      </div>

      {expanded && (
        <div className="ab__replay-detail">
          <div className="ab__replay-cid-row">
            <span>CID:</span> <CIDDisplay cid={archive.cid} gateway />
          </div>
          {archive.source_types?.length > 0 && (
            <div className="ab__replay-sources">
              Sources: {archive.source_types.join(', ')}
            </div>
          )}
          {archive.created_at && (
            <div className="ab__replay-created">
              Created {formatDistanceToNow(new Date(archive.created_at), { addSuffix: true })}
            </div>
          )}
          <div className="ab__replay-actions">
            <button
              className="ab__action-btn"
              onClick={() => onVerify(archive.cid)}
              disabled={verifying === archive.cid}
            >
              {verifying === archive.cid ? <Loader2 size={10} className="spin" /> : <Shield size={10} />}
              Verify
            </button>
            <button className="ab__action-btn" onClick={() => onDownload(archive.cid)}>
              <Download size={10} /> Download
            </button>
            <button className="ab__action-btn" onClick={() => onRestore(archive.cid)}>
              <RotateCcw size={10} /> Restore
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main component
// ---------------------------------------------------------------------------

function ArchiveBrowser({ onClose }) {
  const [status, setStatus] = useState(null);
  const [sweeps, setSweeps] = useState([]);
  const [archives, setArchives] = useState([]);
  const [loading, setLoading] = useState(true);
  const [sweepPage, setSweepPage] = useState(0);
  const [verifying, setVerifying] = useState(null);
  const [verifyResults, setVerifyResults] = useState([]);
  const [createOpen, setCreateOpen] = useState(false);
  const [actionMsg, setActionMsg] = useState(null);

  const PAGE_SIZE = 50;

  // Fetch all data
  const loadData = useCallback(async () => {
    try {
      const [s, sw, ar] = await Promise.all([
        fetchJSON('/archive/status').catch(() => null),
        fetchJSON('/archive/sweeps', { limit: PAGE_SIZE, offset: sweepPage * PAGE_SIZE }).catch(() => []),
        fetchJSON('/archive/archives').catch(() => []),
      ]);
      setStatus(s);
      setSweeps(Array.isArray(sw) ? sw : []);
      setArchives(Array.isArray(ar) ? ar : []);
    } catch (err) {
      console.error('Archive data fetch failed:', err);
    }
    setLoading(false);
  }, [sweepPage]);

  useEffect(() => {
    loadData();
    const id = setInterval(loadData, POLL_MS);
    return () => clearInterval(id);
  }, [loadData]);

  // Close on Escape
  useEffect(() => {
    const handler = (e) => { if (e.key === 'Escape' && !createOpen) onClose(); };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [onClose, createOpen]);

  // Actions
  const handleVerify = useCallback(async (cid) => {
    setVerifying(cid);
    try {
      const result = await postJSON(`/archive/archives/${cid}/verify`);
      setVerifyResults((prev) => [
        { cid, valid: result.valid, message: result.message, ts: new Date().toISOString() },
        ...prev.filter((r) => r.cid !== cid),
      ]);
    } catch (err) {
      setVerifyResults((prev) => [
        { cid, valid: false, message: err.message, ts: new Date().toISOString() },
        ...prev.filter((r) => r.cid !== cid),
      ]);
    }
    setVerifying(null);
  }, []);

  const handleDownload = useCallback(async (cid) => {
    try {
      const data = await fetchJSON(`/archive/archives/${cid}/download`);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `archive_${cid.slice(0, 12)}.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setActionMsg(`Download failed: ${err.message}`);
      setTimeout(() => setActionMsg(null), 4000);
    }
  }, []);

  const handleRestore = useCallback(async (cid) => {
    if (!confirm('Restore observations from this archive into the database?')) return;
    try {
      const result = await postJSON(`/archive/archives/${cid}/restore`);
      setActionMsg(`Restored ${result.observations_restored} observations`);
    } catch (err) {
      setActionMsg(`Restore failed: ${err.message}`);
    }
    setTimeout(() => setActionMsg(null), 4000);
  }, []);

  const handleCleanup = useCallback(async () => {
    try {
      const result = await postJSON('/archive/cleanup');
      setActionMsg(`Cleanup: ${result.unpinned} unpinned, ${result.errors} errors`);
      loadData();
    } catch (err) {
      setActionMsg(`Cleanup failed: ${err.message}`);
    }
    setTimeout(() => setActionMsg(null), 4000);
  }, [loadData]);

  const handleGC = useCallback(async () => {
    try {
      const result = await postJSON('/archive/gc');
      setActionMsg(result.success ? 'GC completed' : 'GC failed');
      loadData();
    } catch (err) {
      setActionMsg(`GC failed: ${err.message}`);
    }
    setTimeout(() => setActionMsg(null), 4000);
  }, [loadData]);

  const handleVerifyAll = useCallback(async () => {
    const allCids = [
      ...sweeps.map((s) => s.cid),
      ...archives.map((a) => a.cid),
    ].filter(Boolean).slice(0, 20);

    for (const cid of allCids) {
      await handleVerify(cid);
    }
  }, [sweeps, archives, handleVerify]);

  return (
    <div className="ab-overlay fade-in" onClick={onClose}>
      <div className="ab-panel slide-in-right" onClick={(e) => e.stopPropagation()}>
        {/* Header */}
        <header className="ab__header">
          <div className="ab__title">
            <HardDrive size={14} />
            <span>Archive Browser</span>
          </div>
          <button className="ab__close" onClick={onClose}><X size={14} /></button>
        </header>

        {/* Status bar */}
        <StatusBar status={status} />

        {/* Action message toast */}
        {actionMsg && (
          <div className="ab__toast">{actionMsg}</div>
        )}

        <div className="ab__body">
          {loading && <div className="ab__loading">Loading archive data...</div>}

          {!loading && (
            <>
              {/* =========================================================
               * Sweep Archives (table)
               * ======================================================= */}
              <div className="ab__section">
                <div className="ab__section-header">
                  <Database size={12} />
                  <span>Sweep Archives</span>
                  <span className="ab__section-count">{sweeps.length}</span>
                </div>

                {sweeps.length === 0 ? (
                  <div className="ab__empty">No archived sweeps found.</div>
                ) : (
                  <div className="ab__table-wrap">
                    <table className="ab__table">
                      <thead>
                        <tr>
                          <th>Sweep ID</th>
                          <th>Date</th>
                          <th>Obs</th>
                          <th>CID</th>
                          <th>Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {sweeps.map((s) => (
                          <SweepRow
                            key={s.cid || s.sweep_id}
                            sweep={s}
                            onVerify={handleVerify}
                            onDownload={handleDownload}
                            onRestore={handleRestore}
                            verifying={verifying}
                          />
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {/* Pagination */}
                {sweeps.length >= PAGE_SIZE && (
                  <div className="ab__pagination">
                    <button
                      className="ab__page-btn"
                      onClick={() => setSweepPage((p) => Math.max(0, p - 1))}
                      disabled={sweepPage === 0}
                    >
                      Prev
                    </button>
                    <span className="ab__page-label">Page {sweepPage + 1}</span>
                    <button
                      className="ab__page-btn"
                      onClick={() => setSweepPage((p) => p + 1)}
                    >
                      Next
                    </button>
                  </div>
                )}
              </div>

              {/* =========================================================
               * Replay Archives (cards)
               * ======================================================= */}
              <div className="ab__section">
                <div className="ab__section-header">
                  <HardDrive size={12} />
                  <span>Replay Archives</span>
                  <span className="ab__section-count">{archives.length}</span>
                  <button
                    className="ab__create-btn"
                    onClick={() => setCreateOpen(true)}
                  >
                    <Plus size={10} /> Create
                  </button>
                </div>

                {archives.length === 0 ? (
                  <div className="ab__empty">No replay archives found.</div>
                ) : (
                  archives.map((a) => (
                    <ReplayCard
                      key={a.cid}
                      archive={a}
                      onVerify={handleVerify}
                      onDownload={handleDownload}
                      onRestore={handleRestore}
                      verifying={verifying}
                    />
                  ))
                )}
              </div>

              {/* =========================================================
               * Integrity & Maintenance
               * ======================================================= */}
              <div className="ab__section">
                <div className="ab__section-header">
                  <Shield size={12} />
                  <span>Integrity & Maintenance</span>
                </div>

                <div className="ab__maint-actions">
                  <button className="ab__action-btn" onClick={handleVerifyAll}>
                    <Shield size={10} /> Verify All
                  </button>
                  <button className="ab__action-btn" onClick={handleCleanup}>
                    <Trash2 size={10} /> Cleanup
                  </button>
                  <button className="ab__action-btn" onClick={handleGC}>
                    <RotateCcw size={10} /> Run GC
                  </button>
                </div>

                {verifyResults.length > 0 && (
                  <div className="ab__verify-results">
                    {verifyResults.slice(0, 10).map((r) => (
                      <div
                        key={r.cid + r.ts}
                        className={clsx('ab__verify-row', r.valid ? 'ab__verify-row--pass' : 'ab__verify-row--fail')}
                      >
                        {r.valid ? <CheckCircle2 size={10} /> : <XCircle size={10} />}
                        <CIDDisplay cid={r.cid} />
                        <span className="ab__verify-msg">{r.message}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>

      {/* Create archive modal */}
      {createOpen && (
        <ArchiveCreateModal
          onClose={() => setCreateOpen(false)}
          onCreated={loadData}
        />
      )}
    </div>
  );
}

export default memo(ArchiveBrowser);
