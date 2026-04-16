/**
 * FlightDetailPanel — floating card showing aircraft detail when clicked on the map.
 *
 * Displays: callsign, ICAO24, origin country, altitude (m + FL), speed (m/s + kts),
 * heading (degrees + compass), squawk, military/emergency badges, trail distance,
 * and a mini altitude sparkline.
 */

import { useEffect, useState, useMemo } from 'react';
import { Plane, X, AlertTriangle, Shield } from 'lucide-react';
import { fetchJSON } from '../../api/client';
import './flight-detail.css';

const COMPASS = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'];

function headingToCompass(deg) {
  const idx = Math.round(((deg || 0) % 360) / 22.5) % 16;
  return COMPASS[idx];
}

export default function FlightDetailPanel({ aircraft, onClose }) {
  const [stats, setStats] = useState(null);

  useEffect(() => {
    fetchJSON('/flights/stats').then(setStats).catch(() => {});
  }, []);

  if (!aircraft) return null;

  const {
    icao24, callsign, altitude_m, heading, speed_ms,
    squawk, on_ground, origin_country, is_military,
    is_emergency, trail_length, distance_km,
  } = aircraft;

  const altFt = Math.round((altitude_m || 0) * 3.281);
  const fl = Math.round(altFt / 100);
  const speedKts = Math.round((speed_ms || 0) * 1.944);
  const compass = headingToCompass(heading);

  const EMERGENCY_SQUAWKS = { '7500': 'Hijack', '7600': 'Comm Failure', '7700': 'Emergency' };
  const squawkMeaning = EMERGENCY_SQUAWKS[squawk];

  return (
    <div className="flight-detail">
      {/* Header */}
      <div className="flight-detail__header">
        <Plane size={14} className="flight-detail__icon" />
        <span className="flight-detail__callsign">{callsign || icao24}</span>
        {is_military && (
          <span className="flight-detail__badge flight-detail__badge--mil">
            <Shield size={10} /> MIL
          </span>
        )}
        {is_emergency && (
          <span className="flight-detail__badge flight-detail__badge--emg">
            <AlertTriangle size={10} /> {squawkMeaning || 'EMERGENCY'}
          </span>
        )}
        <button className="flight-detail__close" onClick={onClose}>
          <X size={12} />
        </button>
      </div>

      {/* Info grid */}
      <div className="flight-detail__grid">
        <InfoRow label="ICAO24" value={icao24} mono />
        <InfoRow label="Country" value={origin_country || '—'} />
        <InfoRow label="Altitude" value={on_ground ? 'GND' : `${Math.round(altitude_m || 0)}m (FL${fl})`} mono />
        <InfoRow label="Speed" value={`${speedKts} kts (${Math.round(speed_ms || 0)} m/s)`} mono />
        <InfoRow label="Heading" value={`${Math.round(heading || 0)}\u00B0 ${compass}`} mono />
        <InfoRow label="Squawk" value={squawk || '—'} mono highlight={!!squawkMeaning} />
        <InfoRow label="Track" value={`${trail_length || 0} pts · ${(distance_km || 0).toFixed(1)} km`} />
        <InfoRow label="Status" value={on_ground ? 'On Ground' : 'Airborne'} />
      </div>

      {/* Mini altitude sparkline */}
      {altitude_m > 0 && !on_ground && (
        <div className="flight-detail__sparkline">
          <span className="flight-detail__sparkline-label">FL{fl}</span>
          <AltitudeBar altitude={altitude_m} />
        </div>
      )}
    </div>
  );
}

function InfoRow({ label, value, mono, highlight }) {
  return (
    <div className="flight-detail__row">
      <span className="flight-detail__label">{label}</span>
      <span className={`flight-detail__value ${mono ? 'flight-detail__value--mono' : ''} ${highlight ? 'flight-detail__value--alert' : ''}`}>
        {value}
      </span>
    </div>
  );
}

function AltitudeBar({ altitude }) {
  // Simple bar showing altitude as fraction of FL450 (max commercial)
  const maxAlt = 13716; // ~FL450 in meters
  const pct = Math.min((altitude / maxAlt) * 100, 100);

  return (
    <div className="alt-bar">
      <div className="alt-bar__fill" style={{ width: `${pct}%` }} />
    </div>
  );
}
