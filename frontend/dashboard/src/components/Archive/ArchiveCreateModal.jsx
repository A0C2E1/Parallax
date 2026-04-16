/**
 * ArchiveCreateModal — modal for creating new IPFS replay archives.
 *
 * Provides date range inputs, description, optional map-bounds bbox,
 * and a create button that calls POST /api/v1/archive/archives.
 */

import { useState, useEffect, useCallback, memo } from 'react';
import { X, Archive, MapPin, Loader2, CheckCircle2 } from 'lucide-react';
import useStore from '../../store';
import { postJSON } from '../../api/client';
import CIDDisplay from './CIDDisplay';
import './archive-create-modal.css';

function ArchiveCreateModal({ onClose, onCreated }) {
  const mapState = useStore((s) => s.mapState);

  const [timeStart, setTimeStart] = useState('');
  const [timeEnd, setTimeEnd] = useState('');
  const [description, setDescription] = useState('');
  const [useMapBounds, setUseMapBounds] = useState(false);
  const [includeHistorical, setIncludeHistorical] = useState(true);
  const [creating, setCreating] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  // Default to last 7 days
  useEffect(() => {
    const now = new Date();
    const weekAgo = new Date(now.getTime() - 7 * 86_400_000);
    setTimeEnd(now.toISOString().slice(0, 16));
    setTimeStart(weekAgo.toISOString().slice(0, 16));
  }, []);

  // Close on Escape
  useEffect(() => {
    const handler = (e) => { if (e.key === 'Escape' && !creating) onClose(); };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [onClose, creating]);

  // Compute approximate bbox from map viewport
  const getBbox = useCallback(() => {
    if (!useMapBounds || !mapState) return undefined;
    // Approximate bbox from center + zoom
    const [lon, lat] = mapState.center;
    const zoom = mapState.zoom;
    const span = 180 / Math.pow(2, zoom);
    return [
      lon - span,  // min_lon
      lat - span * 0.6,  // min_lat
      lon + span,  // max_lon
      lat + span * 0.6,  // max_lat
    ];
  }, [useMapBounds, mapState]);

  const handleCreate = useCallback(async () => {
    if (!timeStart || !timeEnd) return;

    setCreating(true);
    setError(null);
    setResult(null);

    try {
      const body = {
        time_start: new Date(timeStart).toISOString(),
        time_end: new Date(timeEnd).toISOString(),
        description: description.trim(),
        include_historical: includeHistorical,
      };

      const bbox = getBbox();
      if (bbox) body.bbox = bbox;

      const data = await postJSON('/archive/archives', body);
      setResult(data);
      onCreated?.();
    } catch (err) {
      setError(err.message);
    }
    setCreating(false);
  }, [timeStart, timeEnd, description, includeHistorical, getBbox, onCreated]);

  return (
    <div className="acm-overlay fade-in" onClick={(e) => { if (!creating) onClose(); }}>
      <div className="acm-modal slide-in-bottom" onClick={(e) => e.stopPropagation()}>
        <header className="acm__header">
          <div className="acm__title">
            <Archive size={14} />
            <span>Create Replay Archive</span>
          </div>
          <button className="acm__close" onClick={onClose} disabled={creating}>
            <X size={14} />
          </button>
        </header>

        <div className="acm__body">
          {/* Date range */}
          <div className="acm__field">
            <label className="acm__label">Time Range</label>
            <div className="acm__date-row">
              <input
                className="acm__date"
                type="datetime-local"
                value={timeStart}
                onChange={(e) => setTimeStart(e.target.value)}
              />
              <span className="acm__date-sep">to</span>
              <input
                className="acm__date"
                type="datetime-local"
                value={timeEnd}
                onChange={(e) => setTimeEnd(e.target.value)}
              />
            </div>
          </div>

          {/* Description */}
          <div className="acm__field">
            <label className="acm__label">Description</label>
            <textarea
              className="acm__textarea"
              placeholder="What is this archive for?"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={2}
            />
          </div>

          {/* Options */}
          <div className="acm__options">
            <label className="acm__checkbox">
              <input
                type="checkbox"
                checked={useMapBounds}
                onChange={(e) => setUseMapBounds(e.target.checked)}
              />
              <MapPin size={11} />
              <span>Use current map bounds</span>
            </label>
            <label className="acm__checkbox">
              <input
                type="checkbox"
                checked={includeHistorical}
                onChange={(e) => setIncludeHistorical(e.target.checked)}
              />
              <span>Include historical events</span>
            </label>
          </div>

          {useMapBounds && mapState && (
            <div className="acm__bbox-preview">
              Center: {mapState.center[1].toFixed(2)}, {mapState.center[0].toFixed(2)} | Zoom: {mapState.zoom}
            </div>
          )}

          {/* Error */}
          {error && (
            <div className="acm__error">{error}</div>
          )}

          {/* Result */}
          {result && (
            <div className="acm__result">
              <CheckCircle2 size={14} />
              <div className="acm__result-info">
                <div className="acm__result-row">
                  <span>CID:</span>
                  <CIDDisplay cid={result.cid} gateway />
                </div>
                <div className="acm__result-row">
                  <span>{result.manifest?.observation_count ?? 0} observations</span>
                  <span>{result.manifest?.event_count ?? 0} events</span>
                  <span>{result.size_kb?.toFixed(0) ?? 0} KB</span>
                </div>
                {result.verified && (
                  <div className="acm__result-verified">Integrity verified</div>
                )}
              </div>
            </div>
          )}
        </div>

        <footer className="acm__footer">
          <button className="acm__btn acm__btn--cancel" onClick={onClose} disabled={creating}>
            {result ? 'Close' : 'Cancel'}
          </button>
          {!result && (
            <button
              className="acm__btn acm__btn--create"
              onClick={handleCreate}
              disabled={creating || !timeStart || !timeEnd}
            >
              {creating ? <Loader2 size={12} className="spin" /> : <Archive size={12} />}
              {creating ? 'Creating...' : 'Create Archive'}
            </button>
          )}
        </footer>
      </div>
    </div>
  );
}

export default memo(ArchiveCreateModal);
