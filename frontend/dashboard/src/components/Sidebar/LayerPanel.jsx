/**
 * LayerPanel — data-layer toggles with coloured indicators and observation counts.
 *
 * Each toggle is wired to the Zustand `layers` slice and calls `toggleLayer`.
 * Observation counts are derived by grouping the current observations array
 * by source_type.
 */

import { useMemo } from 'react';
import {
  Crosshair,
  Flame,
  Orbit,
  Archive,
  Plane,
  Ship,
  Radio,
  RadioTower,
  Wifi,
  WifiOff,
} from 'lucide-react';
import useStore from '../../store';
import './sidebar.css';

/** Layer definitions — order determines render order in the panel. */
const LAYER_DEFS = [
  { id: 'conflict',    label: 'Conflict Events', color: '#ef4444', Icon: Crosshair,  sourceTypes: ['api_acled', 'api_gdelt'] },
  { id: 'thermal',     label: 'Thermal / FIRMS', color: '#f97316', Icon: Flame,       sourceTypes: ['api_firms'] },
  { id: 'orbital',     label: 'ISS / Orbital',   color: '#06b6d4', Icon: Orbit,       sourceTypes: ['iss_ephemeris'] },
  { id: 'historical',  label: 'Historical',      color: '#a855f7', Icon: Archive,     sourceTypes: ['historical_conflict'] },
  { id: 'flights',     label: 'Flights / ADS-B', color: '#22d3ee', Icon: Plane,       sourceTypes: ['api_adsb'] },
  { id: 'maritime',    label: 'Maritime / AIS',   color: '#0ea5e9', Icon: Ship,        sourceTypes: ['api_ais'] },
  { id: 'radiation',   label: 'Radiation',        color: '#facc15', Icon: RadioTower,  sourceTypes: ['api_radiation'] },
  { id: 'gps_jamming', label: 'GPS Jamming',      color: '#f43f5e', Icon: WifiOff,     sourceTypes: ['api_gps_jamming'] },
  { id: 'csi',         label: 'WiFi CSI',         color: '#8b5cf6', Icon: Wifi,        sourceTypes: ['wifi_csi'] },
  { id: 'rf',          label: 'RF / Sub-GHz',     color: '#10b981', Icon: Radio,       sourceTypes: ['rf_flipper'] },
];

export default function LayerPanel() {
  const layers = useStore((s) => s.layers);
  const toggleLayer = useStore((s) => s.toggleLayer);
  const observations = useStore((s) => s.observations);

  /** Count observations per source_type group. */
  const counts = useMemo(() => {
    const map = {};
    for (const obs of observations) {
      const st = obs.source_type;
      map[st] = (map[st] || 0) + 1;
    }
    // Roll up into layer IDs
    const result = {};
    for (const def of LAYER_DEFS) {
      result[def.id] = def.sourceTypes.reduce((sum, st) => sum + (map[st] || 0), 0);
    }
    return result;
  }, [observations]);

  return (
    <section className="layer-panel">
      <h3 className="layer-panel__heading">Data Layers</h3>

      <div className="layer-panel__list">
        {LAYER_DEFS.map((def) => (
          <LayerToggle
            key={def.id}
            def={def}
            active={!!layers[def.id]}
            count={counts[def.id] || 0}
            onToggle={() => toggleLayer(def.id)}
          />
        ))}
      </div>
    </section>
  );
}

function LayerToggle({ def, active, count, onToggle }) {
  const { Icon, label, color } = def;

  return (
    <button
      className={`layer-toggle ${active ? 'layer-toggle--active' : ''}`}
      onClick={onToggle}
      type="button"
    >
      <span
        className="layer-toggle__dot"
        style={{ background: active ? color : 'var(--text-muted)' }}
      />

      <Icon size={14} className="layer-toggle__icon" style={{ color: active ? color : 'var(--text-muted)' }} />

      <span className="layer-toggle__label">{label}</span>

      {count > 0 && (
        <span className="layer-toggle__count" style={{ color }}>
          {count > 999 ? `${(count / 1000).toFixed(1)}k` : count}
        </span>
      )}

      <span className={`layer-toggle__switch ${active ? 'layer-toggle__switch--on' : ''}`}>
        <span className="layer-toggle__knob" />
      </span>
    </button>
  );
}
