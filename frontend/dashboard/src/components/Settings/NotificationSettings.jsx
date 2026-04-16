/**
 * NotificationSettings — per-tier notification controls with sound settings.
 *
 * Integrates into the SettingsPanel alongside the ThemePicker.
 */

import { Bell, BellOff, Volume2 } from 'lucide-react';
import './notification-settings.css';

export default function NotificationSettings({ permission, settings, onUpdate, onRequestPermission, onTest }) {
  const { enabled, flashAlerts, priorityAlerts, routineAlerts, soundEnabled, soundVolume } = settings;

  return (
    <div className="notif-settings">
      <h3 className="notif-settings__heading">Notifications</h3>

      {/* Permission status */}
      {permission !== 'granted' && (
        <div className="notif-settings__permission">
          <span className="notif-settings__permission-text">
            {permission === 'denied'
              ? 'Notifications blocked by browser. Enable in browser settings.'
              : 'Desktop notifications not yet enabled.'}
          </span>
          {permission === 'default' && (
            <button className="notif-settings__enable-btn" onClick={onRequestPermission}>
              Enable
            </button>
          )}
        </div>
      )}

      {/* Master toggle */}
      <ToggleRow
        label="Enable notifications"
        icon={enabled ? <Bell size={13} /> : <BellOff size={13} />}
        checked={enabled}
        onChange={(v) => onUpdate({ enabled: v })}
      />

      {/* Per-tier toggles */}
      <div className="notif-settings__tiers">
        <ToggleRow
          label="FLASH alerts"
          sublabel="Multi-domain, high confidence"
          dotColor="#ef4444"
          checked={flashAlerts}
          onChange={(v) => onUpdate({ flashAlerts: v })}
          disabled={!enabled}
        />
        <ToggleRow
          label="PRIORITY alerts"
          sublabel="Strong single-domain"
          dotColor="#f59e0b"
          checked={priorityAlerts}
          onChange={(v) => onUpdate({ priorityAlerts: v })}
          disabled={!enabled}
        />
        <ToggleRow
          label="ROUTINE alerts"
          sublabel="Low confidence (can be noisy)"
          dotColor="#3b82f6"
          checked={routineAlerts}
          onChange={(v) => onUpdate({ routineAlerts: v })}
          disabled={!enabled}
        />
      </div>

      {/* Sound settings */}
      <div className="notif-settings__sound">
        <ToggleRow
          label="Alert sound"
          icon={<Volume2 size={13} />}
          sublabel="Two-tone audio for FLASH alerts"
          checked={soundEnabled}
          onChange={(v) => onUpdate({ soundEnabled: v })}
          disabled={!enabled}
        />
        {soundEnabled && enabled && (
          <div className="notif-settings__volume">
            <span className="notif-settings__volume-label">Volume</span>
            <input
              type="range"
              min="0"
              max="1"
              step="0.1"
              value={soundVolume}
              onChange={(e) => onUpdate({ soundVolume: parseFloat(e.target.value) })}
              className="notif-settings__slider"
            />
            <span className="notif-settings__volume-value">{Math.round(soundVolume * 100)}%</span>
          </div>
        )}
      </div>

      {/* Test button */}
      {permission === 'granted' && enabled && (
        <button className="notif-settings__test-btn" onClick={onTest}>
          Send test notification
        </button>
      )}
    </div>
  );
}

function ToggleRow({ label, sublabel, icon, dotColor, checked, onChange, disabled }) {
  return (
    <label className={`notif-toggle ${disabled ? 'notif-toggle--disabled' : ''}`}>
      <div className="notif-toggle__left">
        {icon && <span className="notif-toggle__icon">{icon}</span>}
        {dotColor && (
          <span className="notif-toggle__dot" style={{ background: checked ? dotColor : 'var(--text-muted)' }} />
        )}
        <div>
          <span className="notif-toggle__label">{label}</span>
          {sublabel && <span className="notif-toggle__sublabel">{sublabel}</span>}
        </div>
      </div>
      <div
        className={`notif-toggle__switch ${checked ? 'notif-toggle__switch--on' : ''}`}
        onClick={(e) => { e.preventDefault(); if (!disabled) onChange(!checked); }}
      >
        <span className="notif-toggle__knob" />
      </div>
    </label>
  );
}
