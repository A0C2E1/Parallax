/**
 * useNotifications — desktop notification system for critical alerts.
 *
 * Manages browser Notification API permissions, per-tier settings,
 * audio alerts, and localStorage persistence.
 *
 * FLASH alerts stay visible until dismissed and play an alert tone.
 * Clicking a notification focuses the dashboard and selects the event.
 */

import { useState, useCallback, useRef } from 'react';
import useStore from '../store';

const SETTINGS_KEY = 'orbital-notification-settings';
const DISMISSED_KEY = 'orbital-notification-banner-dismissed';

const DEFAULT_SETTINGS = {
  enabled: true,
  flashAlerts: true,
  priorityAlerts: true,
  routineAlerts: false,
  soundEnabled: true,
  soundVolume: 0.5,
};

export default function useNotifications() {
  const [permission, setPermission] = useState(() => {
    if (typeof Notification === 'undefined') return 'denied';
    return Notification.permission;
  });

  const [settings, setSettings] = useState(() => {
    try {
      const stored = localStorage.getItem(SETTINGS_KEY);
      return stored ? { ...DEFAULT_SETTINGS, ...JSON.parse(stored) } : { ...DEFAULT_SETTINGS };
    } catch {
      return { ...DEFAULT_SETTINGS };
    }
  });

  const [bannerDismissed, setBannerDismissed] = useState(() => {
    return localStorage.getItem(DISMISSED_KEY) === 'true';
  });

  const audioCtxRef = useRef(null);

  /**
   * Request browser notification permission (shows the browser prompt).
   */
  const requestPermission = useCallback(async () => {
    if (typeof Notification === 'undefined') return 'denied';
    if (Notification.permission !== 'default') {
      setPermission(Notification.permission);
      return Notification.permission;
    }
    const result = await Notification.requestPermission();
    setPermission(result);
    return result;
  }, []);

  /**
   * Dismiss the notification permission banner.
   */
  const dismissBanner = useCallback(() => {
    setBannerDismissed(true);
    localStorage.setItem(DISMISSED_KEY, 'true');
  }, []);

  /**
   * Send a desktop notification for a candidate event.
   */
  const notify = useCallback((event) => {
    if (!settings.enabled) return;
    if (typeof Notification === 'undefined') return;
    if (Notification.permission !== 'granted') return;

    const tier = event.alert_tier;
    if (tier === 'routine' && !settings.routineAlerts) return;
    if (tier === 'priority' && !settings.priorityAlerts) return;
    if (tier === 'flash' && !settings.flashAlerts) return;

    const tierLabels = { flash: 'FLASH', priority: 'PRIORITY', routine: 'ROUTINE' };

    const title = `[${tierLabels[tier] || tier}] ${event.event_type_candidate || 'Alert'}`;
    const body = event.explanation_summary || 'New alert detected by Orbital SIGINT';

    try {
      const notification = new Notification(title, {
        body,
        icon: '/favicon.ico',
        tag: event.event_id || `alert-${Date.now()}`,
        requireInteraction: tier === 'flash',
        silent: !settings.soundEnabled,
      });

      notification.onclick = () => {
        window.focus();
        useStore.getState().setSelectedEvent(event);
        notification.close();
      };
    } catch {
      // Notification API may fail in some contexts
    }

    // Play alert sound for FLASH
    if (settings.soundEnabled && tier === 'flash') {
      playAlertSound(settings.soundVolume, audioCtxRef);
    }
  }, [settings]);

  /**
   * Update notification settings and persist.
   */
  const updateSettings = useCallback((patch) => {
    setSettings((prev) => {
      const merged = { ...prev, ...patch };
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(merged));
      return merged;
    });
  }, []);

  /**
   * Send a test notification.
   */
  const sendTest = useCallback(() => {
    notify({
      event_id: 'test-' + Date.now(),
      alert_tier: 'priority',
      event_type_candidate: 'Test Notification',
      explanation_summary: 'This is a test notification from Orbital SIGINT Systems.',
    });
  }, [notify]);

  // Whether to show the permission banner
  const showBanner = permission === 'default' && !bannerDismissed;

  return {
    permission,
    settings,
    showBanner,
    requestPermission,
    dismissBanner,
    notify,
    updateSettings,
    sendTest,
  };
}

// ---------------------------------------------------------------------------
// Alert sound via Web Audio API
// ---------------------------------------------------------------------------

function playAlertSound(volume, ctxRef) {
  try {
    if (!ctxRef.current) {
      ctxRef.current = new (window.AudioContext || window.webkitAudioContext)();
    }
    const ctx = ctxRef.current;

    // Two-tone alert: A5 (880Hz) → E6 (1319Hz)
    const now = ctx.currentTime;

    // First tone
    const osc1 = ctx.createOscillator();
    const gain1 = ctx.createGain();
    osc1.connect(gain1);
    gain1.connect(ctx.destination);
    osc1.frequency.value = 880;
    gain1.gain.setValueAtTime(volume * 0.6, now);
    gain1.gain.exponentialRampToValueAtTime(0.001, now + 0.15);
    osc1.start(now);
    osc1.stop(now + 0.15);

    // Second tone (higher, after brief gap)
    const osc2 = ctx.createOscillator();
    const gain2 = ctx.createGain();
    osc2.connect(gain2);
    gain2.connect(ctx.destination);
    osc2.frequency.value = 1319;
    gain2.gain.setValueAtTime(volume * 0.6, now + 0.2);
    gain2.gain.exponentialRampToValueAtTime(0.001, now + 0.5);
    osc2.start(now + 0.2);
    osc2.stop(now + 0.5);
  } catch {
    // Audio API may not be available
  }
}
