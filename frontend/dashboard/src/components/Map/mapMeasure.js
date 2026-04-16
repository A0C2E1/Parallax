/**
 * Measurement calculation utilities for the map tools.
 *
 * All calculations use WGS84 spherical model (Haversine) for distances
 * and spherical excess for polygon areas. Accurate to ~0.3% for typical use.
 */

const R = 6371; // Earth radius in km

function toRad(deg) {
  return (deg * Math.PI) / 180;
}

/**
 * Haversine great-circle distance between two points.
 * @returns {number} Distance in km.
 */
export function haversine(lat1, lon1, lat2, lon2) {
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
  return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

/**
 * Total path distance along a sequence of [lng, lat] coordinates.
 * @param {Array<[number, number]>} coords - Array of [lng, lat] pairs.
 * @returns {number} Total distance in km.
 */
export function pathDistance(coords) {
  let total = 0;
  for (let i = 1; i < coords.length; i++) {
    total += haversine(coords[i - 1][1], coords[i - 1][0], coords[i][1], coords[i][0]);
  }
  return total;
}

/**
 * Segment distances along a path.
 * @param {Array<[number, number]>} coords - Array of [lng, lat] pairs.
 * @returns {Array<{ midpoint: [number, number], distance: number }>}
 */
export function segmentDistances(coords) {
  const segments = [];
  for (let i = 1; i < coords.length; i++) {
    const d = haversine(coords[i - 1][1], coords[i - 1][0], coords[i][1], coords[i][0]);
    segments.push({
      midpoint: [
        (coords[i - 1][0] + coords[i][0]) / 2,
        (coords[i - 1][1] + coords[i][1]) / 2,
      ],
      distance: d,
    });
  }
  return segments;
}

/**
 * Geodesic polygon area using spherical excess formula.
 * @param {Array<[number, number]>} coords - Ring of [lng, lat] pairs (first != last).
 * @returns {number} Area in km².
 */
export function polygonArea(coords) {
  if (coords.length < 3) return 0;

  // Close the ring if not already closed
  const ring = [...coords];
  if (ring[0][0] !== ring[ring.length - 1][0] || ring[0][1] !== ring[ring.length - 1][1]) {
    ring.push(ring[0]);
  }

  // Shoelace formula on spherical coordinates (approximate for small polygons)
  let sum = 0;
  for (let i = 0; i < ring.length - 1; i++) {
    const lon1 = toRad(ring[i][0]);
    const lat1 = toRad(ring[i][1]);
    const lon2 = toRad(ring[i + 1][0]);
    const lat2 = toRad(ring[i + 1][1]);
    sum += (lon2 - lon1) * (2 + Math.sin(lat1) + Math.sin(lat2));
  }

  return Math.abs((sum * R * R) / 2);
}

/**
 * Generate a circle polygon (GeoJSON coordinates) around a center point.
 * @param {[number, number]} center - [lng, lat]
 * @param {number} radiusKm - Radius in km
 * @param {number} steps - Number of polygon vertices (default 64)
 * @returns {Array<[number, number]>} Ring of [lng, lat] coordinates.
 */
export function circleCoords(center, radiusKm, steps = 64) {
  const [lng, lat] = center;
  const coords = [];
  for (let i = 0; i <= steps; i++) {
    const angle = (i / steps) * 2 * Math.PI;
    const dLat = (radiusKm / R) * Math.cos(angle);
    const dLng = (radiusKm / (R * Math.cos(toRad(lat)))) * Math.sin(angle);
    coords.push([lng + dLng * (180 / Math.PI), lat + dLat * (180 / Math.PI)]);
  }
  return coords;
}

/**
 * Format a distance for display.
 */
export function formatDistance(km) {
  if (km < 0.1) return `${Math.round(km * 1000)} m`;
  if (km < 1) return `${(km * 1000).toFixed(0)} m`;
  if (km < 100) return `${km.toFixed(1)} km`;
  return `${Math.round(km)} km`;
}

/**
 * Format an area for display.
 */
export function formatArea(km2) {
  if (km2 < 0.01) return `${Math.round(km2 * 1e6)} m\u00B2`;
  if (km2 < 1) return `${(km2 * 1e6).toFixed(0)} m\u00B2`;
  return `${km2.toFixed(1)} km\u00B2`;
}
