/**
 * ArchitectureView — interactive 6-layer system architecture diagram.
 *
 * Full-page overlay with live status indicators fetched from the API.
 * SVG-based for interactivity (hover tooltips, click navigation, zoom/pan).
 * Auto-refreshes every 30 seconds.
 */

import { useEffect, useState, useRef, useCallback } from 'react';
import { X, Cpu } from 'lucide-react';
import { fetchJSON } from '../../api/client';
import ArchitectureNode from './ArchitectureNode';
import './architecture.css';

const REFRESH_MS = 30_000;

export default function ArchitectureView({ onClose }) {
  const [data, setData] = useState(null);
  const [viewBox, setViewBox] = useState({ x: 0, y: 0, w: 1200, h: 800 });
  const svgRef = useRef(null);
  const dragRef = useRef(null);

  // Fetch live status
  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const [cluster, rules, sweeps, models] = await Promise.all([
          fetchJSON('/health/cluster').catch(() => ({})),
          fetchJSON('/rules/').catch(() => []),
          fetchJSON('/sweeps/', { limit: 1 }).catch(() => []),
          fetchJSON('/models/active').catch(() => []),
        ]);
        if (!cancelled) {
          setData({ cluster, rules, sweeps, models });
        }
      } catch { /* ignore */ }
    }

    load();
    const id = setInterval(load, REFRESH_MS);
    return () => { cancelled = true; clearInterval(id); };
  }, []);

  // Close on Escape
  useEffect(() => {
    const h = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [onClose]);

  // Zoom via scroll
  const handleWheel = useCallback((e) => {
    e.preventDefault();
    const scale = e.deltaY > 0 ? 1.1 : 0.9;
    setViewBox((vb) => {
      const cx = vb.x + vb.w / 2;
      const cy = vb.y + vb.h / 2;
      const nw = vb.w * scale;
      const nh = vb.h * scale;
      return { x: cx - nw / 2, y: cy - nh / 2, w: nw, h: nh };
    });
  }, []);

  // Pan via drag
  const handleMouseDown = useCallback((e) => {
    if (e.target.closest('.arch-node')) return;
    dragRef.current = { startX: e.clientX, startY: e.clientY, vb: { ...viewBox } };
  }, [viewBox]);

  const handleMouseMove = useCallback((e) => {
    if (!dragRef.current) return;
    const svg = svgRef.current;
    if (!svg) return;
    const rect = svg.getBoundingClientRect();
    const scaleX = viewBox.w / rect.width;
    const scaleY = viewBox.h / rect.height;
    const dx = (e.clientX - dragRef.current.startX) * scaleX;
    const dy = (e.clientY - dragRef.current.startY) * scaleY;
    setViewBox({
      x: dragRef.current.vb.x - dx,
      y: dragRef.current.vb.y - dy,
      w: dragRef.current.vb.w,
      h: dragRef.current.vb.h,
    });
  }, [viewBox]);

  const handleMouseUp = useCallback(() => {
    dragRef.current = null;
  }, []);

  // Helpers
  const nodeStatus = (name) => {
    const n = data?.cluster?.[name];
    return n?.health || 'offline';
  };

  const lastSweep = data?.sweeps?.[0];
  const sweepObs = lastSweep?.observation_count ?? 0;
  const ruleCount = data?.rules?.length ?? 0;
  const modelCount = data?.models?.length ?? 0;

  const sourceActive = (type) => {
    if (!lastSweep) return 'offline';
    const succeeded = lastSweep.sources_succeeded || [];
    const failed = lastSweep.sources_failed || [];
    if (succeeded.some((s) => s.includes(type))) return 'active';
    if (failed.some((s) => s.includes(type))) return 'error';
    return 'offline';
  };

  return (
    <div className="arch-overlay" onClick={onClose}>
      <div className="arch-panel" onClick={(e) => e.stopPropagation()}>
        {/* Header */}
        <header className="arch-panel__header">
          <div className="arch-panel__title">
            <Cpu size={14} />
            System Architecture
          </div>
          <div className="arch-panel__status">
            <span className="arch-panel__status-item">
              Sweep: {sweepObs} obs
            </span>
            <span className="arch-panel__status-item">
              Rules: {ruleCount}
            </span>
            <span className="arch-panel__status-item">
              Models: {modelCount}
            </span>
          </div>
          <button className="arch-panel__close" onClick={onClose}>
            <X size={16} />
          </button>
        </header>

        {/* SVG Diagram */}
        <div className="arch-panel__body">
          <svg
            ref={svgRef}
            className="arch-svg"
            viewBox={`${viewBox.x} ${viewBox.y} ${viewBox.w} ${viewBox.h}`}
            onWheel={handleWheel}
            onMouseDown={handleMouseDown}
            onMouseMove={handleMouseMove}
            onMouseUp={handleMouseUp}
            onMouseLeave={handleMouseUp}
          >
            {/* Background */}
            <rect x={-200} y={-100} width={1600} height={1000} fill="#0a0e17" />

            {/* ---- Layer Labels ---- */}
            <text className="arch-layer-label" x={15} y={70}>A: Source Ingestion</text>
            <text className="arch-layer-label" x={15} y={190}>B: Normalization</text>
            <text className="arch-layer-label" x={15} y={310}>C: Event Store</text>
            <text className="arch-layer-label" x={15} y={430}>D: Inference</text>
            <text className="arch-layer-label" x={15} y={565}>E: Operator Interface</text>
            <text className="arch-layer-label" x={15} y={690}>F: Orchestration</text>

            {/* ---- Layer A: Sources (y=80-140) ---- */}
            {/* Local sensors */}
            <ArchitectureNode label="ESP32 CSI" sublabel="4x WiFi sensing" status={nodeStatus('nexus-master') === 'online' ? 'active' : 'offline'} x={30} y={80} width={105} height={50} tooltip="UDP:5005 → Rust Ingestion" />
            <ArchitectureNode label="Flipper Zero" sublabel="433MHz Sub-GHz" status="active" x={145} y={80} width={105} height={50} tooltip="USB Serial → Rust Ingestion" />
            <ArchitectureNode label="HackRF One" sublabel="1-6 GHz SDR" status="future" x={260} y={80} width={105} height={50} tooltip="Future: broadband SDR" />
            <ArchitectureNode label="KrakenSDR" sublabel="5ch DF" status="future" x={375} y={80} width={105} height={50} tooltip="Future: direction finding" />

            {/* API sources */}
            <ArchitectureNode label="ACLED" sublabel="Armed conflict" status={sourceActive('acled')} x={510} y={80} width={80} height={50} tooltip="api_acled" />
            <ArchitectureNode label="GDELT" sublabel="News/media" status={sourceActive('gdelt')} x={600} y={80} width={80} height={50} tooltip="api_gdelt" />
            <ArchitectureNode label="FIRMS" sublabel="Thermal/fire" status={sourceActive('firms')} x={690} y={80} width={80} height={50} tooltip="api_firms" />
            <ArchitectureNode label="OpenSky" sublabel="ADS-B flights" status={sourceActive('adsb')} x={780} y={80} width={80} height={50} tooltip="api_adsb" />
            <ArchitectureNode label="CelesTrak" sublabel="Orbital TLE" status={sourceActive('iss')} x={870} y={80} width={85} height={50} tooltip="iss_ephemeris" />
            <ArchitectureNode label="AIS" sublabel="Maritime" status={sourceActive('ais')} x={965} y={80} width={70} height={50} tooltip="api_ais" />
            <ArchitectureNode label="Radiation" sublabel="Safecast" status={sourceActive('radiation')} x={1045} y={80} width={75} height={50} tooltip="api_radiation" />
            <ArchitectureNode label="NOAA" sublabel="Seismic" status={sourceActive('noaa')} x={1130} y={80} width={60} height={50} tooltip="api_noaa" />

            {/* ---- Connection lines A → B ---- */}
            <line className="arch-connection" x1={200} y1={130} x2={200} y2={200} />
            <line className="arch-connection" x1={700} y1={130} x2={600} y2={200} />

            {/* ---- Layer B: Normalization (y=200-260) ---- */}
            <ArchitectureNode label="Rust Ingestion" sublabel="UDP + Serial parser" status={nodeStatus('nexus-master')} x={80} y={200} width={130} height={50} tooltip="nexus-master:5005" />
            <ArchitectureNode label="Source Modules" sublabel="Crucix pattern" status={nodeStatus('nexus-admin')} x={280} y={200} width={130} height={50} count={`${sweepObs} obs`} tooltip="12 async sources" />
            <ArchitectureNode label="RF Features" sublabel="PSD + waterfall" status="future" x={480} y={200} width={120} height={50} tooltip="services/normalization/rf_features.py" />
            <ArchitectureNode label="ISS Geometry" sublabel="SGP4 orbital" status="active" x={670} y={200} width={120} height={50} tooltip="Slant range, elevation, footprint" />
            <ArchitectureNode label="Sweep Delta" sublabel="Diff analysis" status="active" x={860} y={200} width={120} height={50} tooltip="Cross-sweep change detection" />

            {/* ---- Connection lines B → C ---- */}
            <line className="arch-connection" x1={400} y1={250} x2={400} y2={320} />
            <line className="arch-connection" x1={200} y1={250} x2={250} y2={320} />

            {/* ---- Layer C: Event Store (y=320-380) ---- */}
            <ArchitectureNode label="PostgreSQL" sublabel="PostGIS + uuid-ossp" status={data?.cluster?._system?.db_connection ? 'online' : 'error'} x={200} y={320} width={150} height={50} tooltip="nexus-master:5432" />
            <ArchitectureNode label="Redis" sublabel="Pub/Sub + queue" status={data?.cluster?._system?.redis_connection ? 'online' : 'error'} x={420} y={320} width={130} height={50} tooltip="nexus-master:6379" />
            <ArchitectureNode label="NFS Archive" sublabel="SigMF + raw data" status={data?.cluster?._system?.nfs_mounted ? 'online' : 'offline'} x={620} y={320} width={130} height={50} tooltip="nexus-storage: 1.8TB" />
            <ArchitectureNode label="SigMF" sublabel="IQ metadata" status="active" x={820} y={320} width={110} height={50} tooltip="Signal Metadata Format" />

            {/* ---- Connection lines C → D ---- */}
            <line className="arch-connection" x1={300} y1={370} x2={300} y2={440} />
            <line className="arch-connection" x1={300} y1={370} x2={550} y2={440} />
            <line className="arch-connection" x1={300} y1={370} x2={750} y2={440} />

            {/* ---- Layer D: Inference (y=440-510) ---- */}
            <ArchitectureNode label="Rules Engine" sublabel="Deterministic" status="active" color="#3b82f6" x={120} y={440} width={140} height={55} count={`${ruleCount} rules`} tooltip="10 cross-domain rules" />
            <ArchitectureNode label="Anomaly Det." sublabel="IF + OCSVM + AE" status={nodeStatus('nexus-ai')} color="#8b5cf6" x={320} y={440} width={140} height={55} count={`${modelCount} mdl`} tooltip="nexus-ai: Hailo-8L" />
            <ArchitectureNode label="CSI Intel" sublabel="Presence + Motion" status="active" color="#06b6d4" x={520} y={440} width={140} height={55} tooltip="ESP32 WiFi sensing pipeline" />
            <ArchitectureNode label="Correlation" sublabel="HDBSCAN + Graph" status="active" color="#f59e0b" x={720} y={440} width={140} height={55} tooltip="Multi-source event fusion" />
            <ArchitectureNode label="Alert Tier" sublabel="FLASH/PRI/RTN" status="active" x={920} y={440} width={120} height={55} tooltip="Confidence → tier mapping" />

            {/* ---- Connection lines D → E ---- */}
            <line className="arch-connection" x1={400} y1={495} x2={400} y2={575} />

            {/* ---- Layer E: Operator Interface (y=575-640) ---- */}
            <ArchitectureNode label="FastAPI" sublabel="REST + WebSocket" status={nodeStatus('nexus-admin')} x={120} y={575} width={130} height={50} tooltip="nexus-admin:8768" />
            <ArchitectureNode label="MapLibre GL" sublabel="Geospatial viz" status="active" x={310} y={575} width={120} height={50} tooltip="Open-source vector maps" />
            <ArchitectureNode label="Timeline" sublabel="Replay controls" status="active" x={490} y={575} width={110} height={50} tooltip="Temporal navigation" />
            <ArchitectureNode label="Alert Feed" sublabel="FLASH + PRIORITY" status="active" x={660} y={575} width={110} height={50} tooltip="Live alert stream" />
            <ArchitectureNode label="Evidence" sublabel="Event analysis" status="active" x={830} y={575} width={110} height={50} tooltip="ISS geometry + confidence" />
            <ArchitectureNode label="SDR Panel" sublabel="Spectrum + DF" status="future" x={1000} y={575} width={110} height={50} tooltip="PSD + waterfall + bearings" />

            {/* ---- Connection lines E → F ---- */}
            <line className="arch-connection" x1={400} y1={625} x2={400} y2={700} />

            {/* ---- Layer F: Orchestration (y=700-760) ---- */}
            <ArchitectureNode label="K3s" sublabel="Kubernetes" status="active" color="#326ce5" x={120} y={700} width={150} height={48} tooltip="5-node Pi cluster" />
            <ArchitectureNode label="WireGuard" sublabel="10.42.0.0/24 mesh" status="active" color="#88171a" x={330} y={700} width={150} height={48} tooltip="Encrypted inter-node" />
            <ArchitectureNode label="Helm" sublabel="Chart v0.1.0" status="active" color="#0f1689" x={540} y={700} width={150} height={48} tooltip="Declarative deployment" />
            <ArchitectureNode label="Docker" sublabel="ARM64 + AMD64" status="active" color="#2496ed" x={750} y={700} width={150} height={48} tooltip="Multi-arch buildx" />
            <ArchitectureNode label="NFS v4.1" sublabel="Shared storage" status={data?.cluster?._system?.nfs_mounted ? 'online' : 'offline'} x={960} y={700} width={150} height={48} tooltip="nexus-storage exports" />
          </svg>
        </div>
      </div>
    </div>
  );
}
