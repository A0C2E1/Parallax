/**
 * useWebSocket — manages the live observation WebSocket connection.
 *
 * Connects on mount, dispatches observations to the Zustand store,
 * reconnects with exponential backoff on disconnect.
 */

import { useEffect, useRef, useCallback } from 'react';
import useStore from '../store';

const INITIAL_DELAY_MS = 1_000;
const MAX_DELAY_MS = 30_000;
const HEARTBEAT_MS = 30_000;

export default function useWebSocket() {
  const setWsConnected = useStore((s) => s.setWsConnected);
  const pushObservation = useStore((s) => s.pushObservation);
  const wsConnected = useStore((s) => s.wsConnected);

  const wsRef = useRef(null);
  const delayRef = useRef(INITIAL_DELAY_MS);
  const reconnectTimer = useRef(null);
  const heartbeatTimer = useRef(null);
  const intentionalClose = useRef(false);

  const buildUrl = useCallback(() => {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    return `${proto}//${window.location.host}/api/v1/observations/stream`;
  }, []);

  const stopHeartbeat = useCallback(() => {
    if (heartbeatTimer.current) {
      clearInterval(heartbeatTimer.current);
      heartbeatTimer.current = null;
    }
  }, []);

  const startHeartbeat = useCallback(() => {
    stopHeartbeat();
    heartbeatTimer.current = setInterval(() => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: 'ping' }));
      }
    }, HEARTBEAT_MS);
  }, [stopHeartbeat]);

  const connect = useCallback(() => {
    if (wsRef.current && wsRef.current.readyState <= WebSocket.OPEN) return;

    intentionalClose.current = false;
    const url = buildUrl();

    try {
      const ws = new WebSocket(url);

      ws.onopen = () => {
        delayRef.current = INITIAL_DELAY_MS;
        setWsConnected(true);
        startHeartbeat();
      };

      ws.onmessage = (evt) => {
        try {
          const data = JSON.parse(evt.data);
          if (data.observation_id || data.source_type) {
            pushObservation(data);
          }
        } catch {
          // Non-JSON or non-observation message
        }
      };

      ws.onclose = () => {
        stopHeartbeat();
        setWsConnected(false);
        if (!intentionalClose.current) {
          reconnectTimer.current = setTimeout(() => {
            connect();
          }, delayRef.current);
          delayRef.current = Math.min(delayRef.current * 2, MAX_DELAY_MS);
        }
      };

      ws.onerror = () => {
        // onclose fires after onerror
      };

      wsRef.current = ws;
    } catch {
      reconnectTimer.current = setTimeout(connect, delayRef.current);
      delayRef.current = Math.min(delayRef.current * 2, MAX_DELAY_MS);
    }
  }, [buildUrl, setWsConnected, pushObservation, startHeartbeat, stopHeartbeat]);

  const disconnect = useCallback(() => {
    intentionalClose.current = true;
    stopHeartbeat();
    if (reconnectTimer.current) {
      clearTimeout(reconnectTimer.current);
      reconnectTimer.current = null;
    }
    if (wsRef.current) {
      wsRef.current.close(1000, 'Client disconnect');
      wsRef.current = null;
    }
    setWsConnected(false);
  }, [setWsConnected, stopHeartbeat]);

  // Connect on mount, disconnect on unmount
  useEffect(() => {
    connect();
    return () => disconnect();
  }, [connect, disconnect]);

  return { connected: wsConnected };
}
