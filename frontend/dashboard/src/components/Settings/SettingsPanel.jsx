/**
 * SettingsPanel — slide-in panel for application settings.
 *
 * Contains: Theme picker, Notification settings.
 * Accessible via the settings gear button in TopBar.
 */

import { useEffect } from 'react';
import { X, Settings } from 'lucide-react';
import ThemePicker from './ThemePicker';
import NotificationSettings from './NotificationSettings';
import './settings-panel.css';

export default function SettingsPanel({
  currentThemeId, onThemeChange,
  notifPermission, notifSettings, onNotifUpdate, onNotifRequestPermission, onNotifTest,
  onClose,
}) {
  // Close on Escape
  useEffect(() => {
    const h = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [onClose]);

  return (
    <div className="settings-overlay fade-in" onClick={onClose}>
      <div
        className="settings-panel slide-in-right"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="settings-panel__header">
          <div className="settings-panel__title">
            <Settings size={14} />
            <span>Settings</span>
          </div>
          <button className="settings-panel__close" onClick={onClose}>
            <X size={14} />
          </button>
        </header>

        <div className="settings-panel__body">
          <ThemePicker
            currentThemeId={currentThemeId}
            onThemeChange={onThemeChange}
          />
          <NotificationSettings
            permission={notifPermission}
            settings={notifSettings}
            onUpdate={onNotifUpdate}
            onRequestPermission={onNotifRequestPermission}
            onTest={onNotifTest}
          />
        </div>
      </div>
    </div>
  );
}
