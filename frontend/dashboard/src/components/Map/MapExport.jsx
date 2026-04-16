/**
 * MapExport — screenshot, GeoJSON export, and CSV export from the map.
 *
 * Integrated into the measurement toolbar as additional buttons.
 * PNG export captures the canvas with a metadata legend overlay.
 */

import { useCallback } from 'react';
import { Camera, Download, FileJson, FileSpreadsheet } from 'lucide-react';
import './measure-tools.css';

/**
 * MapExportTools — export buttons for the measurement toolbar.
 */
export default function MapExportTools({ mapRef }) {
  // ------------------------------------------------------------------
  // PNG Screenshot
  // ------------------------------------------------------------------
  const exportPNG = useCallback(() => {
    const map = mapRef?.current;
    if (!map) return;

    // Render the map canvas to an image
    const canvas = map.getCanvas();
    const dataUrl = canvas.toDataURL('image/png');

    // Create an offscreen canvas to add legend overlay
    const offscreen = document.createElement('canvas');
    offscreen.width = canvas.width;
    offscreen.height = canvas.height;
    const ctx = offscreen.getContext('2d');

    // Draw the map
    const img = new Image();
    img.onload = () => {
      ctx.drawImage(img, 0, 0);

      // Add legend bar at bottom
      const barH = 32 * devicePixelRatio;
      ctx.fillStyle = 'rgba(10, 14, 23, 0.85)';
      ctx.fillRect(0, offscreen.height - barH, offscreen.width, barH);

      ctx.font = `${11 * devicePixelRatio}px "JetBrains Mono", monospace`;
      ctx.fillStyle = '#94a3b8';

      const now = new Date().toISOString().replace('T', ' ').slice(0, 19) + 'Z';
      const center = map.getCenter();
      const zoom = map.getZoom().toFixed(1);
      const legend = `Orbital SIGINT | ${now} | ${center.lat.toFixed(4)}, ${center.lng.toFixed(4)} | z${zoom}`;

      ctx.fillText(legend, 10 * devicePixelRatio, offscreen.height - 10 * devicePixelRatio);

      // Trigger download
      const link = document.createElement('a');
      link.download = `orbital_sigint_${now.replace(/[\s:]/g, '').replace('Z', '')}.png`;
      link.href = offscreen.toDataURL('image/png');
      link.click();
    };
    img.src = dataUrl;
  }, [mapRef]);

  // ------------------------------------------------------------------
  // GeoJSON Export (visible features)
  // ------------------------------------------------------------------
  const exportGeoJSON = useCallback(() => {
    const map = mapRef?.current;
    if (!map) return;

    // Query all visible features in the viewport
    const features = map.queryRenderedFeatures();

    // Deduplicate by id and filter to our data layers
    const seen = new Set();
    const unique = [];
    for (const f of features) {
      const id = f.properties?.observation_id || f.properties?.event_id || f.id;
      if (id && seen.has(id)) continue;
      if (id) seen.add(id);

      // Only include our data layers, not basemap features
      if (f.source && !f.source.startsWith('carto') && f.source !== 'composite') {
        unique.push({
          type: 'Feature',
          geometry: f.geometry,
          properties: f.properties,
        });
      }
    }

    const geojson = { type: 'FeatureCollection', features: unique };
    downloadJSON(geojson, 'orbital_sigint_export.geojson');
  }, [mapRef]);

  // ------------------------------------------------------------------
  // CSV Export (events)
  // ------------------------------------------------------------------
  const exportCSV = useCallback(() => {
    const map = mapRef?.current;
    if (!map) return;

    // Get event features
    const features = map.queryRenderedFeatures({ layers: ['events-layer'] });

    if (features.length === 0) {
      alert('No events visible in current view');
      return;
    }

    const headers = [
      'event_id', 'event_type', 'alert_tier', 'confidence',
      'latitude', 'longitude', 'time_start', 'time_end',
      'source_count', 'status', 'explanation',
    ];

    const rows = features.map((f) => {
      const p = f.properties || {};
      const coords = f.geometry?.coordinates || [0, 0];
      return [
        p.event_id || '',
        p.event_type_candidate || '',
        p.alert_tier || '',
        p.confidence_score || '',
        coords[1],
        coords[0],
        p.time_window_start || '',
        p.time_window_end || '',
        p.source_count || '',
        p.status || '',
        (p.explanation_summary || '').replace(/,/g, ';'),
      ].join(',');
    });

    const csv = [headers.join(','), ...rows].join('\n');
    downloadText(csv, 'orbital_sigint_events.csv', 'text/csv');
  }, [mapRef]);

  return (
    <>
      <div className="measure-toolbar__divider" />

      <button
        className="measure-toolbar__btn"
        onClick={exportPNG}
        title="Export map as PNG screenshot"
      >
        <Camera size={16} />
      </button>
      <button
        className="measure-toolbar__btn"
        onClick={exportGeoJSON}
        title="Export visible features as GeoJSON"
      >
        <FileJson size={16} />
      </button>
      <button
        className="measure-toolbar__btn"
        onClick={exportCSV}
        title="Export visible events as CSV"
      >
        <FileSpreadsheet size={16} />
      </button>
    </>
  );
}

// ---------------------------------------------------------------------------
// Download helpers
// ---------------------------------------------------------------------------

function downloadJSON(data, filename) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function downloadText(text, filename, mimeType) {
  const blob = new Blob([text], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
