# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-XX-XX

### Added

#### Architecture
- 6-layer pipeline: Ingestion, Normalization, Event Store, Inference, Interface, Orchestration
- Unified Observation schema with PostGIS spatial support and source-agnostic design
- Sweep runner with parallel source execution (Crucix pattern)
- Sweep delta computation for cross-cycle change detection

#### Data Sources (15 types)
- **API sources:** ACLED armed conflict, GDELT news/media, NASA FIRMS thermal, OpenSky ADS-B, CelesTrak orbital TLE, AISStream maritime, Safecast radiation, NOAA/USGS seismic
- **Derived:** GPS jamming zone detection from ADS-B navigation anomalies
- **Local sensors:** ESP32-S3 WiFi CSI (UDP), Flipper Zero Sub-GHz RF (serial)
- **SDR:** HackRF One broadband capture (synthetic mode), KrakenSDR direction finding (synthetic mode)
- **Historical:** Batch CSV/JSON import with ACLED, Kaggle, SIPRI format support

#### Orbital Mechanics
- ISS orbital geometry computation via SGP4 propagation with CelesTrak TLE data
- 11-field viewing geometry: slant range, elevation angle, ground track distance, time in view, solar conditions, sensor footprint, observability score
- Historical event annotation with ISS pass visibility

#### Analytics Pipeline
- **Rules engine:** 10 deterministic rules — conflict-thermal correlation, source agreement, spatial proximity, GPS jamming, ISS overpass, rate spike, mass casualty threshold, triple-domain, timing overlap, CSI anomaly escalation
- **Anomaly detection:** Isolation forest + one-class SVM + autoencoder ensemble with weighted score fusion
- **WiFi CSI intelligence:** Tier 1 presence detection, Tier 2 motion anomaly (autoencoder), Tier 3 environment fingerprinting (correlation-based)
- **Spatiotemporal correlation:** HDBSCAN density clustering, Bayesian confidence fusion, NetworkX graph-based cross-domain linking
- **Alert tiering:** FLASH (>0.85, multi-domain), PRIORITY (>0.70), ROUTINE (above threshold)

#### SDR Subsystem
- SigMF (Signal Metadata Format) implementation for IQ data archival
- RF feature extraction: PSD, spectral flatness, occupied bandwidth, signal detection
- HackRF One source module with scan plan, SigMF archival, synthetic mode
- KrakenSDR direction-finding source with bearing estimation and least-squares triangulation
- SDR orchestrator with priority-based task queue and preemption
- GNU Radio flowgraph templates (wideband monitor, ISM scanner, ADS-B receiver)
- IQ recording replay service with annotation verification

#### Operator Interface
- FastAPI backend with 50+ endpoints across 13 routers, full OpenAPI documentation
- WebSocket live observation stream with source type filtering
- React + MapLibre GL dark-ops dashboard with toggleable data layers
- Interactive architecture diagram overlay with live status indicators
- SDR visualization: PSD plot, waterfall heatmap, bearing overlay, status panel
- CSI intelligence panel with per-node presence/motion/fingerprint status
- Timeline view with historical replay at configurable speed
- Evidence panel with confidence score, contributing sources, ISS geometry
- Alert feed with FLASH/PRIORITY/ROUTINE tier hierarchy
- Node health panel showing Pi cluster status

#### Infrastructure
- K3s deployment with Helm chart (12 Kubernetes resource templates)
- Multi-stage Docker builds for ARM64 (Pi 5) and AMD64 (ThinkStation)
- WireGuard mesh VPN (10.42.0.0/24) with automated key generation and deployment
- NFS shared storage for IQ recordings, ML models, and replay data
- PostgreSQL 16 + PostGIS 3.4 with Alembic migrations
- Redis 7 for pub/sub observation streaming and sweep coordination
- Cluster health monitor with 30-second check interval

#### Evaluation & Testing
- Historical replay evaluation engine with greedy matching
- Case study analysis framework (Ukraine Q1 2024, Yemen 2024, Gaza 2024)
- Performance tracking with trend analysis and version comparison
- 57+ SDR unit tests, comprehensive unit test suite across all modules
- Deployment verification and smoke test scripts

#### Documentation
- Comprehensive README with architecture, data sources, quick start
- API reference with all 50+ endpoints documented
- Mermaid architecture diagrams (system overview, data flow, network, deployment, analytics)
- Operations runbook (daily ops, troubleshooting, backup, performance tuning)
- Network diagram with VLAN topology and port map
- Deployment guide with step-by-step instructions
- Demo video script with scene-by-scene directions
