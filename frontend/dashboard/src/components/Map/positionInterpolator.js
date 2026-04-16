/**
 * PositionInterpolator — smooth marker movement between data updates.
 *
 * ShadowBroker pattern: when new data arrives every 30s, markers don't
 * teleport — they smoothly animate to their new positions. This is critical
 * for live-updating flight and maritime data where vessels move continuously.
 *
 * Uses smoothstep easing for natural-looking motion.
 */

export class PositionInterpolator {
  /**
   * @param {number} duration - interpolation duration in ms (default 10s)
   */
  constructor(duration = 10_000) {
    this.duration = duration;
    this._positions = new Map(); // feature_id → { current, target, previous, startTime }
    this._maxAge = duration * 3; // purge entries not updated in 3 cycles
  }

  /**
   * Record new target positions from incoming data.
   * @param {Array} features - GeoJSON features with properties.observation_id
   */
  update(features) {
    const now = performance.now();
    const seen = new Set();

    for (const feature of features) {
      const id = feature.properties?.observation_id || feature.properties?.event_id;
      if (!id) continue;

      seen.add(id);
      const [lon, lat] = feature.geometry.coordinates;
      const existing = this._positions.get(id);

      if (existing) {
        // Only update if position actually changed
        if (existing.target.lon !== lon || existing.target.lat !== lat) {
          existing.previous = { ...existing.current };
          existing.target = { lon, lat };
          existing.startTime = now;
        }
      } else {
        this._positions.set(id, {
          current: { lon, lat },
          target: { lon, lat },
          previous: { lon, lat },
          startTime: now,
        });
      }
    }

    // Purge stale entries (features that disappeared)
    if (this._positions.size > features.length * 2) {
      for (const [id, pos] of this._positions) {
        if (!seen.has(id) && now - pos.startTime > this._maxAge) {
          this._positions.delete(id);
        }
      }
    }
  }

  /**
   * Get features with interpolated positions.
   * @param {Array} features - original GeoJSON features
   * @returns {Array} features with smoothly interpolated coordinates
   */
  getInterpolatedFeatures(features) {
    const now = performance.now();

    return features.map((f) => {
      const id = f.properties?.observation_id || f.properties?.event_id;
      const pos = id ? this._positions.get(id) : null;
      if (!pos) return f;

      const elapsed = now - pos.startTime;
      const t = Math.min(elapsed / this.duration, 1);
      const eased = smoothstep(t);

      pos.current = {
        lon: pos.previous.lon + (pos.target.lon - pos.previous.lon) * eased,
        lat: pos.previous.lat + (pos.target.lat - pos.previous.lat) * eased,
      };

      return {
        ...f,
        geometry: {
          type: 'Point',
          coordinates: [pos.current.lon, pos.current.lat],
        },
      };
    });
  }

  /** Number of tracked positions. */
  get size() {
    return this._positions.size;
  }

  /** Clear all tracked positions. */
  clear() {
    this._positions.clear();
  }
}

/** Smoothstep easing: 0→1 with smooth acceleration/deceleration. */
function smoothstep(t) {
  return t * t * (3 - 2 * t);
}
