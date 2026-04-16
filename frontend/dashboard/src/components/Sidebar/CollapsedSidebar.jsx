/**
 * CollapsedSidebar — icon-only vertical strip for medium breakpoint.
 *
 * Shows one icon per data layer + alert bell + rules gear.
 * Hover: flyout panel with full layer toggle or alert list.
 * Click: toggle the corresponding layer.
 * Active layers have colored dots. Alert count badge on bell icon.
 */

import { useState } from 'react';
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
  Bell,
  Settings,
  ChevronRight,
} from 'lucide-react';
import clsx from 'clsx';
import useStore from '../../store';
import './collapsed-sidebar.css';

const LAYER_ICONS = [
  { id: 'conflict',    Icon: Crosshair,  color: '#ef4444', label: 'Conflict' },
  { id: 'thermal',     Icon: Flame,       color: '#f97316', label: 'Thermal' },
  { id: 'orbital',     Icon: Orbit,       color: '#06b6d4', label: 'Orbital' },
  { id: 'historical',  Icon: Archive,     color: '#a855f7', label: 'Historical' },
  { id: 'flights',     Icon: Plane,       color: '#22d3ee', label: 'Flights' },
  { id: 'maritime',    Icon: Ship,        color: '#0ea5e9', label: 'Maritime' },
  { id: 'radiation',   Icon: RadioTower,  color: '#facc15', label: 'Radiation' },
  { id: 'gps_jamming', Icon: WifiOff,     color: '#f43f5e', label: 'GPS Jam' },
  { id: 'csi',         Icon: Wifi,        color: '#8b5cf6', label: 'WiFi CSI' },
  { id: 'rf',          Icon: Radio,       color: '#10b981', label: 'RF' },
];

export default function CollapsedSidebar() {
  const layers = useStore((s) => s.layers);
  const toggleLayer = useStore((s) => s.toggleLayer);
  const alerts = useStore((s) => s.alerts);
  const [hoveredId, setHoveredId] = useState(null);

  const alertCount = alerts.length;

  return (
    <nav className="collapsed-sidebar">
      {/* Layer icons */}
      <div className="collapsed-sidebar__layers">
        {LAYER_ICONS.map(({ id, Icon, color, label }) => {
          const active = !!layers[id];
          return (
            <div
              key={id}
              className="collapsed-sidebar__item"
              onMouseEnter={() => setHoveredId(id)}
              onMouseLeave={() => setHoveredId(null)}
            >
              <button
                className={clsx('collapsed-sidebar__btn', active && 'collapsed-sidebar__btn--active')}
                onClick={() => toggleLayer(id)}
                title={label}
              >
                <Icon
                  size={16}
                  style={{ color: active ? color : 'var(--text-muted)' }}
                />
                {active && (
                  <span
                    className="collapsed-sidebar__dot"
                    style={{ background: color }}
                  />
                )}
              </button>

              {/* Flyout label on hover */}
              {hoveredId === id && (
                <div className="collapsed-sidebar__flyout">
                  <span
                    className="collapsed-sidebar__flyout-dot"
                    style={{ background: active ? color : 'var(--text-muted)' }}
                  />
                  <span className="collapsed-sidebar__flyout-label">{label}</span>
                  <ChevronRight size={10} style={{ color: 'var(--text-muted)' }} />
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Spacer */}
      <div className="collapsed-sidebar__spacer" />

      {/* Alert bell */}
      <div
        className="collapsed-sidebar__item"
        onMouseEnter={() => setHoveredId('alerts')}
        onMouseLeave={() => setHoveredId(null)}
      >
        <button className="collapsed-sidebar__btn" title="Alerts">
          <Bell size={16} style={{ color: alertCount > 0 ? '#ef4444' : 'var(--text-muted)' }} />
          {alertCount > 0 && (
            <span className="collapsed-sidebar__badge">{alertCount > 99 ? '99+' : alertCount}</span>
          )}
        </button>
        {hoveredId === 'alerts' && (
          <div className="collapsed-sidebar__flyout collapsed-sidebar__flyout--wide">
            <span className="collapsed-sidebar__flyout-label">
              {alertCount} alert{alertCount !== 1 ? 's' : ''}
            </span>
          </div>
        )}
      </div>

      {/* Settings */}
      <button className="collapsed-sidebar__btn" title="Settings">
        <Settings size={16} style={{ color: 'var(--text-muted)' }} />
      </button>
    </nav>
  );
}
