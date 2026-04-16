/**
 * EvidencePanel — right slide-in panel showing detailed event information.
 *
 * Sections: header with confidence ring, location, contributing sources,
 * model analysis, ISS orbital geometry (if available), and operator actions.
 */

import { useState, useCallback } from 'react';
import { X, MapPin, Layers, Globe, Brain, Satellite, Shield, ClipboardCheck } from 'lucide-react';
import { format } from 'date-fns';
import clsx from 'clsx';
import useStore from '../../store';
import { updateEventStatus, updateEventNotes } from '../../api/client';
import { acknowledgeEvent, reviewEvent } from '../../api/workflow';
import ConfidenceRing from './ConfidenceRing';
import GeometryDiagram from './GeometryDiagram';
import AuditLog from '../Workflow/AuditLog';
import ChainTimeline from '../Chains/ChainTimeline';
import PatternMatchBadge from '../Patterns/PatternMatchBadge';
import './evidence.css';

const TIER_COLORS = {
  flash: '#ef4444',
  priority: '#f59e0b',
  routine: '#3b82f6',
};

const STATUS_LABELS = {
  tentative: 'Tentative',
  under_review: 'Under Review',
  reviewed: 'Reviewed',
  dismissed: 'Dismissed',
  confirmed_historical_match: 'Confirmed',
  escalated: 'Escalated',
};

const OPERATOR_ID = 'operator-default'; // TODO: replace with auth system

export default function EvidencePanel() {
  const event = useStore((s) => s.selectedEvent);
  const setSelectedEvent = useStore((s) => s.setSelectedEvent);
  const fetchEvents = useStore((s) => s.fetchEvents);

  const [notes, setNotes] = useState('');
  const [saving, setSaving] = useState(false);

  const handleClose = useCallback(() => {
    setSelectedEvent(null);
  }, [setSelectedEvent]);

  const handleStatusUpdate = useCallback(
    async (newStatus) => {
      if (!event?.event_id) return;
      setSaving(true);
      try {
        await updateEventStatus(event.event_id, newStatus);
        if (notes.trim()) {
          await updateEventNotes(event.event_id, notes.trim());
        }
        await fetchEvents({ limit: 50 });
      } catch (err) {
        console.error('Failed to update event:', err);
      }
      setSaving(false);
    },
    [event, notes, fetchEvents],
  );

  if (!event) return null;

  const isHistorical = event._type === 'historical';
  const tier = event.alert_tier || 'routine';
  const tierColor = TIER_COLORS[tier] || TIER_COLORS.routine;
  const confidence = event.confidence_score ?? event.observability_score ?? 0;
  const issGeom = event.iss_geometry || (isHistorical ? event : null);
  const hasIssGeom = issGeom && issGeom.iss_lat !== undefined;

  return (
    <aside className="evidence slide-in-right">
      {/* Close button */}
      <button className="evidence__close" onClick={handleClose}>
        <X size={16} />
      </button>

      <div className="evidence__scroll">
        {/* ================================================================
         * 1. Header
         * ============================================================= */}
        <section className="evidence__section evidence__header">
          <div className="evidence__header-top">
            <div>
              <span
                className="evidence__tier"
                style={{ color: tierColor, borderColor: `${tierColor}55` }}
              >
                {(tier || '').toUpperCase()}
              </span>
              {event.status && (
                <span className="evidence__status">
                  {STATUS_LABELS[event.status] || event.status}
                </span>
              )}
            </div>
            <ConfidenceRing score={confidence} />
          </div>

          <h2 className="evidence__event-type">
            {event.event_type_candidate || event.event_class || event.event_label || 'Event'}
          </h2>

          {(event.time_window_start || event.datetime) && (
            <div className="evidence__time">
              {fmtRange(
                event.time_window_start || event.datetime,
                event.time_window_end,
              )}
            </div>
          )}
        </section>

        {/* ================================================================
         * 2. Location
         * ============================================================= */}
        <section className="evidence__section">
          <h3 className="evidence__heading">
            <MapPin size={13} /> Location
          </h3>

          <div className="evidence__kv">
            <KV label="Latitude" value={fmtCoord(event.lat ?? event._coordinates?.lat)} />
            <KV label="Longitude" value={fmtCoord(event.lon ?? event._coordinates?.lng)} />
            {event.location_radius_m && (
              <KV label="Uncertainty" value={`± ${Math.round(event.location_radius_m)} m`} />
            )}
          </div>
        </section>

        {/* ================================================================
         * 3. Contributing sources
         * ============================================================= */}
        {!isHistorical && (
          <section className="evidence__section">
            <h3 className="evidence__heading">
              <Layers size={13} /> Contributing Sources
            </h3>

            <div className="evidence__source-summary">
              <span>
                <strong>{event.source_count ?? 0}</strong> sources across{' '}
                <strong>{event.domain_count ?? 0}</strong> domains
              </span>
            </div>

            {event.explanation_summary && (
              <p className="evidence__explanation">{event.explanation_summary}</p>
            )}
          </section>
        )}

        {/* ================================================================
         * 4. Model output / analysis
         * ============================================================= */}
        {!isHistorical && (
          <section className="evidence__section">
            <h3 className="evidence__heading">
              <Brain size={13} /> Analysis
            </h3>

            <div className="evidence__kv">
              <KV label="Model" value={event.model_version} />
              <KV label="Confidence" value={confidence ? `${(confidence * 100).toFixed(1)}%` : '—'} />
            </div>

            {event.explanation_detail && (
              <div className="evidence__detail-grid">
                {Object.entries(
                  typeof event.explanation_detail === 'string'
                    ? JSON.parse(event.explanation_detail)
                    : event.explanation_detail,
                ).map(([k, v]) => (
                  <KV key={k} label={k.replace(/_/g, ' ')} value={String(v)} />
                ))}
              </div>
            )}
          </section>
        )}

        {/* ================================================================
         * 5. ISS Orbital Geometry
         * ============================================================= */}
        {hasIssGeom && (
          <section className="evidence__section">
            <h3 className="evidence__heading">
              <Satellite size={13} /> Orbital Geometry
            </h3>

            <GeometryDiagram geometry={issGeom} />

            <div className="evidence__kv evidence__kv--dense">
              <KV label="ISS Lat" value={fmtCoord(issGeom.iss_lat)} />
              <KV label="ISS Lon" value={fmtCoord(issGeom.iss_lon)} />
              <KV label="ISS Alt" value={issGeom.iss_alt_km ? `${issGeom.iss_alt_km.toFixed(1)} km` : '—'} />
              <KV label="Slant Range" value={issGeom.slant_range_km ? `${issGeom.slant_range_km.toFixed(1)} km` : '—'} />
              <KV label="Elevation" value={issGeom.elevation_angle_deg ? `${issGeom.elevation_angle_deg.toFixed(1)}°` : '—'} />
              <KV label="Ground Track" value={issGeom.ground_track_dist_km ? `${issGeom.ground_track_dist_km.toFixed(1)} km` : '—'} />
              <KV label="Time in View" value={issGeom.time_in_view_s ? `${issGeom.time_in_view_s.toFixed(0)} s` : '—'} />
              <KV label="Solar (Ground)" value={issGeom.solar_elevation_deg ? `${issGeom.solar_elevation_deg.toFixed(1)}°` : '—'} />
              <KV label="Solar (ISS)" value={issGeom.solar_angle_iss_deg ? `${issGeom.solar_angle_iss_deg.toFixed(1)}°` : '—'} />
              <KV label="Footprint" value={issGeom.sensor_footprint_km2 ? `${Math.round(issGeom.sensor_footprint_km2).toLocaleString()} km²` : '—'} />
            </div>

            {/* Observability bar */}
            <div className="evidence__obs-bar">
              <span className="evidence__obs-label">Observability</span>
              <div className="evidence__obs-track">
                <div
                  className="evidence__obs-fill"
                  style={{
                    width: `${(issGeom.observability_score ?? 0) * 100}%`,
                    background:
                      (issGeom.observability_score ?? 0) >= 0.7
                        ? '#22c55e'
                        : (issGeom.observability_score ?? 0) >= 0.4
                          ? '#f59e0b'
                          : '#ef4444',
                  }}
                />
              </div>
              <span className="evidence__obs-value">
                {((issGeom.observability_score ?? 0) * 100).toFixed(0)}%
              </span>
            </div>
          </section>
        )}

        {/* ================================================================
         * 5b. Pattern match badge
         * ============================================================= */}
        {!isHistorical && event.event_id && (
          <section className="evidence__section">
            <PatternMatchBadge eventId={event.event_id} />
          </section>
        )}

        {/* ================================================================
         * 5c. Event chain timeline
         * ============================================================= */}
        {!isHistorical && (event.chain_id || event.event_id) && (
          <ChainTimeline chainId={event.chain_id} />
        )}

        {/* ================================================================
         * 6. Operator workflow actions
         * ============================================================= */}
        {!isHistorical && event.event_id && (
          <section className="evidence__section evidence__actions">
            <h3 className="evidence__heading">
              <Shield size={13} /> Operator Actions
            </h3>

            <div className="evidence__status-badge">
              Status: <strong>{STATUS_LABELS[event.status] || event.status}</strong>
            </div>

            <div className="evidence__action-row">
              {event.status === 'tentative' && (
                <button
                  className="action-btn action-btn--ack"
                  disabled={saving}
                  onClick={async () => {
                    setSaving(true);
                    try {
                      await acknowledgeEvent(event.event_id, OPERATOR_ID);
                      await fetchEvents({ limit: 50 });
                    } catch (err) { console.error(err); }
                    setSaving(false);
                  }}
                >
                  Acknowledge
                </button>
              )}
              {(event.status === 'under_review' || event.status === 'escalated') && (
                <>
                  <button
                    className="action-btn action-btn--confirm"
                    disabled={saving}
                    onClick={async () => {
                      setSaving(true);
                      try {
                        await reviewEvent(event.event_id, OPERATOR_ID, 'confirmed', notes.trim());
                        await fetchEvents({ limit: 50 });
                      } catch (err) { console.error(err); }
                      setSaving(false);
                    }}
                  >
                    Confirm
                  </button>
                  <button
                    className="action-btn action-btn--dismiss"
                    disabled={saving}
                    onClick={async () => {
                      if (!notes.trim()) {
                        alert('Notes required when dismissing');
                        return;
                      }
                      setSaving(true);
                      try {
                        await reviewEvent(event.event_id, OPERATOR_ID, 'dismissed', notes.trim());
                        await fetchEvents({ limit: 50 });
                      } catch (err) { console.error(err); }
                      setSaving(false);
                    }}
                  >
                    Dismiss
                  </button>
                  <button
                    className="action-btn action-btn--escalate"
                    disabled={saving}
                    onClick={async () => {
                      setSaving(true);
                      try {
                        await reviewEvent(event.event_id, OPERATOR_ID, 'escalated', notes.trim());
                        await fetchEvents({ limit: 50 });
                      } catch (err) { console.error(err); }
                      setSaving(false);
                    }}
                  >
                    Escalate
                  </button>
                </>
              )}
            </div>

            <textarea
              className="evidence__notes"
              placeholder="Operator notes (required for dismiss)…"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              rows={3}
            />
          </section>
        )}

        {/* ================================================================
         * 7. Audit trail
         * ============================================================= */}
        {!isHistorical && event.event_id && (
          <section className="evidence__section">
            <h3 className="evidence__heading">
              <ClipboardCheck size={13} /> Audit Trail
            </h3>
            <AuditLog eventId={event.event_id} />
          </section>
        )}
      </div>
    </aside>
  );
}

/* ======================================================================
 * Small helper components
 * ==================================================================== */

function KV({ label, value }) {
  return (
    <div className="evidence__kv-row">
      <span className="evidence__kv-key">{label}</span>
      <span className="evidence__kv-val">{value ?? '—'}</span>
    </div>
  );
}

/* ======================================================================
 * Formatting helpers
 * ==================================================================== */

function fmtCoord(v) {
  if (v == null) return '—';
  return Number(v).toFixed(6) + '°';
}

function fmtRange(start, end) {
  try {
    const s = format(new Date(start), "yyyy-MM-dd HH:mm:ss'Z'");
    if (!end) return s;
    const e = format(new Date(end), "HH:mm:ss'Z'");
    return `${s} → ${e}`;
  } catch {
    return String(start);
  }
}
