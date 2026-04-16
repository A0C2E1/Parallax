/**
 * Map performance utilities — LOD control, feature simplification, and render budgeting.
 *
 * These functions implement the ShadowBroker performance patterns:
 * - Level-of-detail: adjust rendered complexity based on zoom level
 * - Feature simplification: strip heavy properties at low zoom
 * - Render budget: limit total features to prevent frame drops
 */

// ---------------------------------------------------------------------------
// Level-of-detail configuration by zoom level
// ---------------------------------------------------------------------------

/**
 * Determine what to render at the current zoom level.
 * @param {number} zoom - current map zoom
 * @returns {Object} layer visibility and data limits
 */
export function getLayerLOD(zoom) {
  return {
    // Individual markers only at medium+ zoom
    showIndividualMarkers: zoom >= 8,
    // Clusters at all zoom levels below 14
    showClusters: zoom < 14,
    // Text labels only when zoomed in enough to read
    showLabels: zoom >= 10,
    // Heatmap layer for overview zoom
    showHeatmap: zoom < 6,
    // Heatmap fades out as clusters fade in
    showClusterHeatmap: zoom >= 4 && zoom < 10,
    // Data request limit — fewer points zoomed out
    maxFeatures: zoom < 3 ? 200 : zoom < 5 ? 500 : zoom < 8 ? 1000 : zoom < 12 ? 3000 : 5000,
  };
}

/**
 * Apply LOD visibility to map layers.
 * @param {maplibregl.Map} map
 */
export function applyLOD(map) {
  const zoom = map.getZoom();
  const lod = getLayerLOD(zoom);

  setVisibility(map, 'events-layer', lod.showIndividualMarkers);
  setVisibility(map, 'events-cluster-layer', lod.showClusters);
  setVisibility(map, 'events-cluster-count', lod.showClusters && lod.showLabels);
  setVisibility(map, 'thermal-heatmap-layer', lod.showHeatmap);
  setVisibility(map, 'thermal-circle-layer', !lod.showHeatmap);
}

function setVisibility(map, layerId, visible) {
  if (map.getLayer(layerId)) {
    map.setLayoutProperty(layerId, 'visibility', visible ? 'visible' : 'none');
  }
}

// ---------------------------------------------------------------------------
// Feature simplification — strip heavy properties at low zoom
// ---------------------------------------------------------------------------

/**
 * For large datasets, strip unnecessary properties to reduce memory and
 * improve setData() performance. MapLibre still needs to parse every feature.
 *
 * @param {Object} geojson - GeoJSON FeatureCollection
 * @param {number} threshold - feature count above which simplification kicks in
 * @returns {Object} simplified GeoJSON
 */
export function simplifyForRendering(geojson, threshold = 3000) {
  if (!geojson?.features || geojson.features.length <= threshold) {
    return geojson;
  }

  return {
    type: 'FeatureCollection',
    features: geojson.features.map((f) => ({
      type: 'Feature',
      geometry: f.geometry,
      properties: {
        // Keep only the properties needed for rendering and interaction
        observation_id: f.properties.observation_id,
        event_id: f.properties.event_id,
        source_type: f.properties.source_type,
        confidence_raw: f.properties.confidence_raw,
        confidence_score: f.properties.confidence_score,
        alert_tier: f.properties.alert_tier,
        timestamp_start: f.properties.timestamp_start,
        // Drop: signal_summary, explanation_summary, supporting_observations, etc.
      },
    })),
  };
}

// ---------------------------------------------------------------------------
// Render budget — cap total rendered features across all sources
// ---------------------------------------------------------------------------

const MAX_TOTAL_FEATURES = 15_000;

/**
 * If total features across all sources exceed the budget, proportionally
 * reduce each source's feature count.
 *
 * @param {Object<string, Object>} sources - { sourceName: geojson }
 * @returns {Object<string, Object>} capped GeoJSON per source
 */
export function applyRenderBudget(sources) {
  const total = Object.values(sources).reduce(
    (sum, gj) => sum + (gj?.features?.length || 0),
    0,
  );

  if (total <= MAX_TOTAL_FEATURES) return sources;

  const ratio = MAX_TOTAL_FEATURES / total;
  const result = {};

  for (const [name, gj] of Object.entries(sources)) {
    if (!gj?.features) {
      result[name] = gj;
      continue;
    }
    const cap = Math.max(10, Math.floor(gj.features.length * ratio));
    result[name] = {
      type: 'FeatureCollection',
      features: gj.features.slice(0, cap),
    };
  }

  return result;
}

// ---------------------------------------------------------------------------
// Cluster property aggregation for enhanced cluster display
// ---------------------------------------------------------------------------

/**
 * Cluster source options with aggregated properties for rendering.
 * Used when creating the events source.
 */
export const CLUSTER_SOURCE_OPTIONS = {
  cluster: true,
  clusterMaxZoom: 14,
  clusterRadius: 50,
  clusterProperties: {
    // Maximum confidence in the cluster (for color grading)
    max_confidence: ['max', ['get', 'confidence_score']],
    // Whether any FLASH alert is in the cluster
    has_flash: ['any', ['==', ['get', 'alert_tier'], 'flash']],
    // Whether any PRIORITY alert is in the cluster
    has_priority: ['any', ['==', ['get', 'alert_tier'], 'priority']],
    // Total source count across clustered events
    total_sources: ['+', ['coalesce', ['get', 'source_count'], 1]],
  },
};
