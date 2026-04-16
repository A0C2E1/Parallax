/**
 * NotificationBanner — dismissable prompt to enable desktop notifications.
 *
 * Shown once when Notification.permission is 'default'.
 * Stores dismissal in localStorage so it doesn't reappear.
 */

import { Bell, X } from 'lucide-react';
import './notification-banner.css';

export default function NotificationBanner({ onEnable, onDismiss }) {
  return (
    <div className="notif-banner">
      <Bell size={14} className="notif-banner__icon" />
      <span className="notif-banner__text">
        Enable desktop notifications to receive <strong>FLASH</strong> alerts instantly
      </span>
      <button className="notif-banner__enable" onClick={onEnable}>
        Enable
      </button>
      <button className="notif-banner__dismiss" onClick={onDismiss} title="Dismiss">
        <X size={14} />
      </button>
    </div>
  );
}
