/**
 * SDR API client — spectrum, bearings, recordings, status, manual capture.
 */

import { fetchJSON, postJSON } from './client';

// ---------------------------------------------------------------------------
// SDR status & orchestrator
// ---------------------------------------------------------------------------

export function getSDRStatus() {
  return fetchJSON('/sdr/status');
}

// ---------------------------------------------------------------------------
// Spectrum data
// ---------------------------------------------------------------------------

/**
 * Latest PSD + frequency axis from active SDR capture.
 * @returns {{ psd_db: number[], freq_hz: number[], center_freq: number,
 *             sample_rate: number, timestamp: string, noise_floor_dbm: number,
 *             peak_power_dbm: number }}
 */
export function getSDRSpectrum() {
  return fetchJSON('/sdr/spectrum');
}

// ---------------------------------------------------------------------------
// SigMF recordings
// ---------------------------------------------------------------------------

/**
 * Recent SigMF recordings.
 * @param {number} [limit=20]
 * @returns {Array<{ filename: string, size_mb: number, duration_s: number,
 *                   center_freq: number, signals_detected: number, timestamp: string }>}
 */
export function getSDRRecordings(limit = 20) {
  return fetchJSON('/sdr/recordings', { limit });
}

// ---------------------------------------------------------------------------
// KrakenSDR bearings
// ---------------------------------------------------------------------------

/**
 * Recent bearing estimates and triangulation results.
 * @returns {{ bearings: Array, triangulations: Array }}
 */
export function getSDRBearings() {
  return fetchJSON('/sdr/bearings');
}

// ---------------------------------------------------------------------------
// Manual capture
// ---------------------------------------------------------------------------

/**
 * Schedule a manual capture task.
 * @param {{ center_freq_hz: number, bandwidth_hz: number,
 *           duration_seconds: number, device: string }} params
 */
export function scheduleCapture(params) {
  return postJSON('/sdr/capture', params);
}
