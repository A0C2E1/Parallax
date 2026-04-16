/**
 * WebSocket client for the live observation stream.
 *
 * Connects to the FastAPI WebSocket endpoint, auto-reconnects with
 * exponential backoff, and pushes incoming observations into the
 * Zustand store.
 */

const INITIAL_RECONNECT_MS = 1_000;
const MAX_RECONNECT_MS = 30_000;
const HEARTBEAT_INTERVAL_MS = 30_000;

export class ObservationWebSocket {
  /** @type {WebSocket | null} */
  #ws = null;
  /** @type {number} */
  #reconnectDelay = INITIAL_RECONNECT_MS;
  /** @type {ReturnType<typeof setTimeout> | null} */
  #reconnectTimer = null;
  /** @type {ReturnType<typeof setInterval> | null} */
  #heartbeatTimer = null;
  /** @type {boolean} */
  #intentionalClose = false;

  /**
   * @param {(obs: object) => void} onMessage  Called with each parsed observation
   * @param {(connected: boolean) => void} onStatusChange  Called on connect/disconnect
   */
  constructor(onMessage, onStatusChange) {
    this.onMessage = onMessage;
    this.onStatusChange = onStatusChange;
  }

  /** Build the WebSocket URL from the current page origin. */
  #buildUrl() {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    return `${proto}//${window.location.host}/api/v1/observations/stream`;
  }

  /** Open the WebSocket connection. */
  connect() {
    if (this.#ws && this.#ws.readyState <= WebSocket.OPEN) {
      return; // already connected or connecting
    }

    this.#intentionalClose = false;
    const url = this.#buildUrl();

    try {
      this.#ws = new WebSocket(url);
    } catch (err) {
      console.error('[WS] Failed to create WebSocket:', err);
      this.#scheduleReconnect();
      return;
    }

    this.#ws.onopen = () => {
      console.info('[WS] Connected to', url);
      this.#reconnectDelay = INITIAL_RECONNECT_MS;
      this.onStatusChange(true);
      this.#startHeartbeat();
    };

    this.#ws.onmessage = (evt) => {
      try {
        const data = JSON.parse(evt.data);
        this.onMessage(data);
      } catch {
        // Non-JSON message (e.g. pong) — ignore
      }
    };

    this.#ws.onclose = (evt) => {
      console.info('[WS] Closed:', evt.code, evt.reason);
      this.#stopHeartbeat();
      this.onStatusChange(false);

      if (!this.#intentionalClose) {
        this.#scheduleReconnect();
      }
    };

    this.#ws.onerror = (err) => {
      console.error('[WS] Error:', err);
      // onclose will fire after onerror — reconnect handled there
    };
  }

  /** Intentionally close the connection. No reconnect. */
  disconnect() {
    this.#intentionalClose = true;
    this.#stopHeartbeat();

    if (this.#reconnectTimer) {
      clearTimeout(this.#reconnectTimer);
      this.#reconnectTimer = null;
    }

    if (this.#ws) {
      this.#ws.close(1000, 'Client disconnect');
      this.#ws = null;
    }

    this.onStatusChange(false);
  }

  /** Schedule a reconnect with exponential backoff. */
  #scheduleReconnect() {
    if (this.#reconnectTimer) return;

    console.info(`[WS] Reconnecting in ${this.#reconnectDelay}ms …`);
    this.#reconnectTimer = setTimeout(() => {
      this.#reconnectTimer = null;
      this.connect();
    }, this.#reconnectDelay);

    // Exponential backoff: 1s → 2s → 4s → 8s → … → 30s max
    this.#reconnectDelay = Math.min(
      this.#reconnectDelay * 2,
      MAX_RECONNECT_MS,
    );
  }

  /** Send a heartbeat ping every 30 s to keep the connection alive. */
  #startHeartbeat() {
    this.#stopHeartbeat();
    this.#heartbeatTimer = setInterval(() => {
      if (this.#ws && this.#ws.readyState === WebSocket.OPEN) {
        this.#ws.send(JSON.stringify({ type: 'ping' }));
      }
    }, HEARTBEAT_INTERVAL_MS);
  }

  #stopHeartbeat() {
    if (this.#heartbeatTimer) {
      clearInterval(this.#heartbeatTimer);
      this.#heartbeatTimer = null;
    }
  }
}

// ---------------------------------------------------------------------------
// Singleton wired to the Zustand store
// ---------------------------------------------------------------------------

/** @type {ObservationWebSocket | null} */
let _instance = null;

/**
 * Get (or create) the singleton WebSocket instance connected to the store.
 *
 * Usage in a React component or effect:
 * ```js
 * import { getObservationWS } from '../api/websocket';
 * useEffect(() => {
 *   const ws = getObservationWS();
 *   ws.connect();
 *   return () => ws.disconnect();
 * }, []);
 * ```
 */
export function getObservationWS() {
  if (_instance) return _instance;

  // Lazy import to avoid circular deps at module load time
  const { default: useStore } = require('../store/index');

  _instance = new ObservationWebSocket(
    // onMessage — push into the observations array
    (obs) => {
      useStore.getState().pushObservation(obs);
    },
    // onStatusChange
    (connected) => {
      useStore.getState().setWsConnected(connected);
    },
  );

  return _instance;
}
