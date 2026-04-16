/**
 * SpectrumDisplay — real-time PSD line chart and waterfall heatmap.
 *
 * Two display modes toggled by buttons:
 * 1. PSD: frequency-domain line chart (cyan trace, noise floor, signal highlights)
 * 2. Waterfall: time-frequency canvas heatmap (newest at top)
 *
 * Data source: GET /api/v1/sdr/spectrum (polled every 5 s).
 */

import { useEffect, useRef, useState, useCallback } from 'react';
import { Radio } from 'lucide-react';
import clsx from 'clsx';
import { getSDRSpectrum } from '../../api/sdr';
import './sdr.css';

const POLL_MS = 5_000;
const WATERFALL_ROWS = 100; // number of time rows to keep

export default function SpectrumDisplay() {
  const [mode, setMode] = useState('psd'); // 'psd' | 'waterfall'
  const [spectrum, setSpectrum] = useState(null);
  const canvasRef = useRef(null);
  const waterfallBuf = useRef([]); // ring buffer of PSD rows

  // Poll spectrum data
  useEffect(() => {
    let cancelled = false;

    async function poll() {
      try {
        const data = await getSDRSpectrum();
        if (!cancelled && data) {
          setSpectrum(data);
          // Append to waterfall buffer
          if (data.psd_db) {
            waterfallBuf.current = [
              data.psd_db,
              ...waterfallBuf.current,
            ].slice(0, WATERFALL_ROWS);
          }
        }
      } catch { /* ignore */ }
    }

    poll();
    const id = setInterval(poll, POLL_MS);
    return () => { cancelled = true; clearInterval(id); };
  }, []);

  // Redraw canvas when spectrum or mode changes
  useEffect(() => {
    if (!canvasRef.current || !spectrum) return;
    const canvas = canvasRef.current;
    const ctx = canvas.getContext('2d');
    const rect = canvas.getBoundingClientRect();
    canvas.width = rect.width * devicePixelRatio;
    canvas.height = rect.height * devicePixelRatio;
    ctx.scale(devicePixelRatio, devicePixelRatio);
    const w = rect.width;
    const h = rect.height;

    if (mode === 'psd') {
      drawPSD(ctx, w, h, spectrum);
    } else {
      drawWaterfall(ctx, w, h, waterfallBuf.current);
    }
  }, [spectrum, mode]);

  const centerMHz = spectrum ? (spectrum.center_freq / 1e6).toFixed(2) : '—';
  const bwMHz = spectrum ? (spectrum.sample_rate / 1e6).toFixed(1) : '—';

  return (
    <div className="spectrum-display">
      <div className="spectrum-display__header">
        <span className="spectrum-display__title">
          <Radio size={10} style={{ marginRight: 4, verticalAlign: 'middle' }} />
          RF Spectrum
        </span>
        <div className="spectrum-display__tabs">
          <button
            className={clsx('spectrum-tab', mode === 'psd' && 'spectrum-tab--active')}
            onClick={() => setMode('psd')}
          >
            PSD
          </button>
          <button
            className={clsx('spectrum-tab', mode === 'waterfall' && 'spectrum-tab--active')}
            onClick={() => setMode('waterfall')}
          >
            Waterfall
          </button>
        </div>
      </div>

      {spectrum ? (
        <div className="spectrum-display__canvas-wrap">
          <canvas ref={canvasRef} className="spectrum-display__canvas" />
        </div>
      ) : (
        <div className="spectrum-display__empty">Awaiting spectrum data…</div>
      )}

      <div className="spectrum-display__info">
        <span>Center: <span className="spectrum-display__info-val">{centerMHz} MHz</span></span>
        <span>BW: <span className="spectrum-display__info-val">{bwMHz} MHz</span></span>
        {spectrum && (
          <span>Peak: <span className="spectrum-display__info-val">
            {spectrum.peak_power_dbm?.toFixed(1) ?? '—'} dBm
          </span></span>
        )}
      </div>
    </div>
  );
}

/* --------------------------------------------------------------------------
 * Canvas drawing helpers
 * ----------------------------------------------------------------------- */

function drawPSD(ctx, w, h, spectrum) {
  const { psd_db, freq_hz, noise_floor_dbm } = spectrum;
  if (!psd_db || !freq_hz) return;

  const n = psd_db.length;
  const dbMin = -120;
  const dbMax = 0;
  const pad = { top: 8, right: 8, bottom: 20, left: 36 };
  const plotW = w - pad.left - pad.right;
  const plotH = h - pad.top - pad.bottom;

  // Background
  ctx.fillStyle = '#0a0e17';
  ctx.fillRect(0, 0, w, h);

  // Grid lines
  ctx.strokeStyle = '#1e2d3d';
  ctx.lineWidth = 0.5;
  for (let db = -100; db <= 0; db += 20) {
    const y = pad.top + plotH * (1 - (db - dbMin) / (dbMax - dbMin));
    ctx.beginPath();
    ctx.moveTo(pad.left, y);
    ctx.lineTo(pad.left + plotW, y);
    ctx.stroke();

    // Y labels
    ctx.fillStyle = '#64748b';
    ctx.font = '9px JetBrains Mono, monospace';
    ctx.textAlign = 'right';
    ctx.fillText(`${db}`, pad.left - 4, y + 3);
  }

  // X axis labels
  const freqMin = freq_hz[0] / 1e6;
  const freqMax = freq_hz[n - 1] / 1e6;
  ctx.fillStyle = '#64748b';
  ctx.textAlign = 'center';
  ctx.font = '9px JetBrains Mono, monospace';
  for (let i = 0; i <= 4; i++) {
    const f = freqMin + (freqMax - freqMin) * (i / 4);
    const x = pad.left + plotW * (i / 4);
    ctx.fillText(`${f.toFixed(1)}`, x, h - 4);
  }

  // Noise floor line
  if (noise_floor_dbm != null) {
    const nfY = pad.top + plotH * (1 - (noise_floor_dbm - dbMin) / (dbMax - dbMin));
    ctx.setLineDash([4, 4]);
    ctx.strokeStyle = '#64748b';
    ctx.lineWidth = 0.8;
    ctx.beginPath();
    ctx.moveTo(pad.left, nfY);
    ctx.lineTo(pad.left + plotW, nfY);
    ctx.stroke();
    ctx.setLineDash([]);
  }

  // Detected signal highlights (above noise_floor + 10 dB)
  const threshold = (noise_floor_dbm ?? -100) + 10;
  ctx.fillStyle = 'rgba(245, 158, 11, 0.08)';
  for (let i = 0; i < n; i++) {
    if (psd_db[i] > threshold) {
      const x = pad.left + (i / n) * plotW;
      const barW = Math.max(1, plotW / n);
      ctx.fillRect(x, pad.top, barW, plotH);
    }
  }

  // PSD trace with glow
  ctx.shadowColor = '#06b6d4';
  ctx.shadowBlur = 4;
  ctx.strokeStyle = '#06b6d4';
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  for (let i = 0; i < n; i++) {
    const x = pad.left + (i / n) * plotW;
    const db = Math.max(dbMin, Math.min(dbMax, psd_db[i]));
    const y = pad.top + plotH * (1 - (db - dbMin) / (dbMax - dbMin));
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.stroke();
  ctx.shadowBlur = 0;
}

function drawWaterfall(ctx, w, h, rows) {
  if (!rows.length) return;

  const n = rows[0].length;
  const nRows = rows.length;
  const dbMin = -120;
  const dbMax = -20;

  // Fill background
  ctx.fillStyle = '#0a0e17';
  ctx.fillRect(0, 0, w, h);

  const rowH = h / Math.max(nRows, 1);

  for (let r = 0; r < nRows; r++) {
    const row = rows[r];
    const colW = w / n;
    const y = r * rowH;

    for (let i = 0; i < n; i++) {
      const db = row[i];
      const norm = Math.max(0, Math.min(1, (db - dbMin) / (dbMax - dbMin)));
      ctx.fillStyle = plasmaColor(norm);
      ctx.fillRect(i * colW, y, colW + 0.5, rowH + 0.5);
    }
  }
}

/** Plasma-ish colormap: dark blue → purple → orange → yellow. */
function plasmaColor(t) {
  // Simplified 4-stop gradient
  const r = Math.round(255 * Math.min(1, t * 2.5));
  const g = Math.round(255 * Math.max(0, Math.min(1, (t - 0.35) * 2.5)));
  const b = Math.round(255 * Math.max(0, 1 - t * 2));
  return `rgb(${r},${g},${b})`;
}
