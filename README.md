# Orbital SIGINT Systems

<!-- CI/CD Status Badges — replace <OWNER> with your GitHub username/org -->
[![CI](https://github.com/Acex215/Parallax/actions/workflows/ci.yaml/badge.svg)](https://github.com/Acex215/Parallax/actions/workflows/ci.yaml)
[![Integration Tests](https://github.com/Acex215/Parallax/actions/workflows/integration.yml/badge.svg)](https://github.com/Acex215/Parallax/actions/workflows/integration.yml)
[![Build Images](https://github.com/Acex215/Parallax/actions/workflows/build-images.yml/badge.svg)](https://github.com/Acex215/Parallax/actions/workflows/build-images.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

> Distributed Multi-Source Anomaly Detection & Event Correlation Platform

A research-grade intelligence fusion platform that ingests data from 15+ independent source types — local RF sensors, satellite thermal imagery, armed conflict databases, flight tracking, maritime AIS, orbital telemetry, radiation monitoring — and produces scored, explainable candidate events through deterministic rules, ML anomaly detection, and spatiotemporal correlation. The entire system runs on a 5-node Raspberry Pi cluster with Hailo AI accelerators, deployed via Helm on K3s. This is a portfolio project demonstrating systems engineering, not a product or defense system.

---

## What This Does

Orbital SIGINT continuously monitors multiple data domains in parallel. Every 15 minutes, the sweep runner queries ACLED for armed conflict events, GDELT for global news, NASA FIRMS for satellite thermal detections, OpenSky for ADS-B flight tracking, CelesTrak for ISS orbital positions, AISStream for maritime vessel data, Safecast for radiation levels, and NOAA/USGS for seismic activity. In real-time, ESP32-S3 WiFi CSI sensors detect indoor presence and motion changes, while a Flipper Zero monitors the 433 MHz ISM band. All data normalizes into a unified Observation schema with geographic coordinates, timestamps, and source-specific signal summaries.

The analytics pipeline evaluates each sweep through 10 deterministic rules (e.g., "armed conflict event within 30 km and 6 hours of a satellite thermal detection"), three ML anomaly models (isolation forest, one-class SVM, autoencoder), and a spatiotemporal correlation engine that clusters observations with HDBSCAN, fuses confidence with Bayesian updating, and links cross-domain evidence through graph analysis. Candidate events are classified into three alert tiers — FLASH (multi-domain, high confidence), PRIORITY (strong single-domain), ROUTINE (pattern analysis) — each with full evidence chains and explainability.

The operator dashboard renders everything on a MapLibre GL map with toggleable data layers, an alert feed with evidence panels, ISS ground track visualization with orbital geometry overlays, timeline replay, and WiFi CSI status panels. Historical events are annotated with ISS viewing geometry (slant range, elevation angle, sensor footprint, observability score) computed via SGP4 propagation. The system is evaluated by replaying historical conflict data against known ground truth and measuring detection rate, precision, F1, and confidence calibration.

<!-- TODO: Replace with actual screenshot -->
![Dashboard Screenshot](docs/demo/dashboard-screenshot-placeholder.png)

---

## Architecture

The platform follows a 6-layer pipeline architecture with clear separation between ingestion, normalization, storage, inference, interface, and orchestration.

```mermaid
graph TB
    subgraph "A: Ingestion"
        SENSORS["Local Sensors<br/>ESP32 CSI, Flipper Zero, SDR"]
        APIS["API Sources<br/>ACLED, GDELT, FIRMS, OpenSky, +8 more"]
    end
    subgraph "B: Normalization"
        NORM["Feature Extraction<br/>RF, Orbital Geometry, Sweep Delta"]
    end
    subgraph "C: Event Store"
        DB["PostgreSQL + PostGIS<br/>Redis Pub/Sub, NFS Archive"]
    end
    subgraph "D: Inference"
        RULES["Rules Engine (10 rules)"]
        ML["Anomaly Detection (IF + SVM + AE)"]
        CORR["Correlation (HDBSCAN + Bayesian + Graph)"]
    end
    subgraph "E: Interface"
        DASH["FastAPI + MapLibre GL Dashboard"]
    end
    SENSORS & APIS --> NORM --> DB --> RULES & ML & CORR --> DASH
```

| Layer | Function | Runs On |
|-------|----------|---------|
| **A — Ingestion** | UDP/serial receivers, 12 async API source modules (Crucix pattern) | nexus-master, nexus-admin |
| **B — Normalization** | RF feature extraction, ISS orbital geometry (SGP4), sweep delta | nexus-admin |
| **C — Event Store** | PostgreSQL+PostGIS observations, Redis pub/sub, NFS SigMF archive | nexus-master, nexus-storage |
| **D — Inference** | 10 deterministic rules, 3 ML models (ONNX), HDBSCAN+Bayesian correlation | nexus-ai (Hailo-8L) |
| **E — Interface** | FastAPI REST+WebSocket, React+MapLibre GL dashboard | nexus-admin |
| **F — Orchestration** | K3s, Helm, WireGuard mesh VPN, cluster health monitoring | All nodes |

See [docs/architecture/system-overview.md](docs/architecture/system-overview.md) and [Mermaid diagrams](docs/architecture/diagrams/) for detailed views.

---

## Screenshots

<!-- Replace these placeholders with actual screenshots -->

| Screenshot | Description |
|------------|-------------|
| *Dashboard overview* | Map with conflict markers, FIRMS thermal heatmap, ISS ground track, ADS-B flights, and alert feed |
| *Evidence panel* | Cross-domain correlation detail: ACLED conflict + FIRMS thermal match with confidence score and explanation |
| *Timeline replay* | Historical data scrubbing at 10x speed with ISS track advancing |
| *Node health* | Pi cluster status showing 5 nodes with service health indicators |
| *Evaluation metrics* | Detection rate, precision, F1, confidence calibration chart |
| *Architecture view* | Interactive SVG system diagram with live status indicators |

---

## Hardware

### Compute Cluster

| Node | Hardware | IP | Role |
|------|----------|----|------|
| nexus-master | Raspberry Pi 5, 8GB, 256GB NVMe | 10.0.20.3 | K3s server, PostgreSQL, Redis, Rust ingestion |
| nexus-ai | Raspberry Pi 5, 8GB, Hailo-8L (26 TOPS) | 10.0.20.4 | ML inference (primary) |
| nexus-ai2 | Raspberry Pi 5, 8GB, Hailo-10H | 10.0.20.6 | Inference overflow, Ollama |
| nexus-storage | Raspberry Pi 5, 4GB, 1.8TB NVMe | 10.0.20.11 | NFS server, IQ archive |
| nexus-admin | Raspberry Pi 500, 8GB | 10.0.20.5 | API, dashboard, sweep runner, internet gateway |

### Sensors

| Device | Interface | Function |
|--------|-----------|----------|
| ESP32-S3 (x4) | UDP 5005 | WiFi CSI collection (802.11n/ac subcarrier amplitude/phase) |
| Flipper Zero | USB serial | Sub-GHz RF scanning (433 MHz ISM band) |
| HackRF One | SoapySDR (future) | 1-6 GHz wideband SDR, SigMF IQ archival |
| KrakenSDR | DoA API (future) | 5-channel coherent direction finding |

### Network

| Component | Purpose |
|-----------|---------|
| GL.iNet BE9300 | OpenWrt router, VLAN 20 (cluster) / VLAN 30 (workstations) |
| TP-Link TL-SG2008P | 8-port managed PoE+ switch for Pi cluster |
| WireGuard mesh | Encrypted 10.42.0.0/24 overlay across all nodes |

**Total hardware cost: under $2,000.**

---

## Data Sources

| Source | `source_type` | Domain | Auth | Update | Status |
|--------|---------------|--------|------|--------|--------|
| ACLED | `api_acled` | Armed conflict | API key | 15 min | Implemented |
| GDELT | `api_gdelt` | News/media events | None | 15 min | Implemented |
| NASA FIRMS | `api_firms` | Satellite thermal | MAP key | 15 min | Implemented |
| OpenSky Network | `api_adsb` | ADS-B flight tracking | Optional | 15 min | Implemented |
| CelesTrak | `iss_ephemeris` | Orbital TLE + SGP4 | None | 15 min | Implemented |
| AISStream | `api_ais` | Maritime AIS | API key | 15 min | Implemented |
| Safecast | `api_radiation` | Radiation monitoring | None | 15 min | Implemented |
| NOAA/USGS | `api_noaa` | Seismic + weather | None | 15 min | Implemented |
| GPS Jamming | `api_gps_jamming` | RF interference zones | Derived | 15 min | Implemented |
| ESP32-S3 CSI | `wifi_csi` | WiFi sensing | Hardware | Real-time | Implemented |
| Flipper Zero | `rf_flipper` | Sub-GHz RF | Hardware | Real-time | Implemented |
| HackRF One | `sdr_hackrf` | Broadband SDR | Hardware | Real-time | Synthetic mode |
| KrakenSDR | `sdr_kraken` | Direction finding | Hardware | Real-time | Synthetic mode |
| Historical Import | `historical_conflict` | Ground truth | Batch | One-time | Implemented |
| External API | `api_external` | Configurable | Varies | Varies | Stub |

---

## Quick Start

### Prerequisites

- Docker + Docker Compose
- Python 3.11+
- Node.js 18+
- (Optional) Raspberry Pi cluster for production deployment

### Local Development

```bash
git clone https://github.com/<org>/orbital-sigint.git
cd orbital-sigint
cp .env.example .env
# Edit .env with API keys (GDELT + CelesTrak work without any keys)

# Start infrastructure (PostgreSQL + PostGIS, Redis)
docker compose -f infra/docker/docker-compose.dev.yaml up -d

# Setup Python environment
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Run database migrations
alembic upgrade head

# Start API server (hot reload)
uvicorn services.api.main:app --host 0.0.0.0 --port 8768 --reload &

# Start frontend dev server
cd frontend/dashboard && npm install && npm run dev &

# Open dashboard
open http://localhost:3000
```

### Import Data & Evaluate

```bash
# Import historical conflict data and compute ISS orbital geometry
./scripts/import/run_initial_import.sh

# Trigger a sweep to populate observations
curl -X POST http://localhost:8768/api/v1/sweeps/trigger

# Train anomaly detection models (optional, needs accumulated data)
python scripts/training/train_anomaly_models.py --export-onnx

# Run evaluation against historical ground truth
python scripts/evaluation/run_evaluation.py --start 2024-01-01 --end 2024-06-30

# Run a case study
python scripts/evaluation/run_case_study.py --study ukraine_2024_q1
```

### Production Deployment (Pi Cluster)

```bash
# Bootstrap all nodes (K3s, WireGuard, NFS)
./infra/pi_deployment/bootstrap-all.sh

# Build images, transfer to cluster, deploy via Helm
./scripts/setup/deploy-production.sh

# Verify deployment
./scripts/setup/verify-deployment.sh

# Access dashboard
open http://10.0.20.5:30080
```

See [Deployment Guide](docs/architecture/deployment-guide.md) for detailed instructions.

---

## Analytics Pipeline

The pipeline runs in 4 stages on every sweep cycle, with correlation running every 4th sweep:

1. **Rules Engine** (always) — 10 deterministic rules: conflict-thermal proximity, source agreement (3+ domains), GPS jamming zones, ISS overpass correlation, rate spike detection, mass casualty thresholds, and more. Fires before any ML.

2. **Anomaly Detection** (always) — Isolation forest (weight 0.40) + one-class SVM per source type (0.35) + sweep-level autoencoder (0.25). Weighted score fusion with tier mapping: >0.85 → FLASH, >0.70 → PRIORITY.

3. **WiFi CSI Intelligence** (real-time) — Three-tier indoor sensing: presence detection (binary classifier), motion anomaly (autoencoder on amplitude variance), environment fingerprinting (correlation-based change detection).

4. **Spatiotemporal Correlation** (every 4 sweeps) — HDBSCAN density clustering in scaled space-time, Bayesian confidence fusion across clusters, NetworkX graph linking cross-domain entities by spatial, temporal, and semantic edges.

See [Analytics Pipeline Diagram](docs/architecture/diagrams/analytics-pipeline.mmd).

---

## Evaluation

The system is evaluated by replaying historical conflict periods through the full pipeline and comparing candidate events against known ground truth.

- **Metrics:** Detection rate (recall), precision, F1 score, false positive rate, confidence calibration, per-tier breakdown, detection delay
- **Ground truth:** ACLED armed conflict data, Kaggle missile strike datasets, SIPRI arms data
- **Case studies:** Ukraine Q1 2024, Yemen/Red Sea 2024, Gaza 2024

```bash
python scripts/evaluation/run_case_study.py --study ukraine_2024_q1
```

See [Evaluation Case Studies](docs/evaluation/case_studies/) and the [API evaluation endpoints](docs/api/api-reference.md#evaluation).

---

## Project Structure

```
orbital-sigint/
├── services/
│   ├── ingestion/          # Rust: UDP/serial receivers, binary protocol parsing
│   ├── sources/            # Python: 12 API source modules (Crucix pattern)
│   │   └── gnuradio/       # GNU Radio flowgraph templates
│   ├── normalization/      # Feature extraction, RF analysis, ISS orbital geometry
│   ├── inference/          # Anomaly detection, CSI pipeline, model registry
│   ├── correlation/        # HDBSCAN clustering, Bayesian fusion, graph linking
│   ├── rules_engine/       # 10 deterministic cross-domain rules
│   ├── replay/             # Historical replay, IQ replay, evaluation engine
│   ├── api/                # FastAPI backend (13 routers, WebSocket, OpenAPI)
│   ├── node_health/        # Cluster health monitoring service
│   ├── shared/             # Pydantic schemas, SigMF, geo utilities
│   └── db/                 # SQLAlchemy models, repository, migrations
├── firmware/
│   ├── esp32_csi/          # Rust: ESP32-S3 WiFi CSI collection firmware
│   └── flipper_bridge/     # Python: Flipper Zero serial bridge
├── frontend/
│   └── dashboard/          # React + MapLibre GL + Zustand + D3
│       └── src/components/ # Map, Timeline, Alerts, Evidence, SDR, CSI, Architecture
├── infra/
│   ├── docker/             # Multi-stage Dockerfiles (ARM64 + AMD64), nginx, build script
│   ├── helm/               # Helm chart with 12 K8s templates
│   ├── wireguard/          # WireGuard mesh VPN generation and deployment
│   └── pi_deployment/      # Node bootstrap, NFS setup, cluster orchestration
├── models/                 # Trained artifacts (.onnx, .hef, .joblib)
├── data/                   # Reference datasets
├── migrations/             # Alembic database migrations
├── tests/                  # pytest unit (57+ SDR tests alone) + integration tests
├── scripts/                # Setup, import, training, evaluation, deployment
└── docs/                   # Architecture, API reference, diagrams, runbook, demo script
```

---

## Technology Stack

| Component | Technology | Role |
|-----------|-----------|------|
| Edge ingestion | Rust | UDP/serial binary protocol parsing, zero-copy |
| API sources | Python 3.11, httpx, asyncio | 12 async source modules |
| Backend | FastAPI, Pydantic v2 | REST API (50+ endpoints), WebSocket, OpenAPI |
| Database | PostgreSQL 16 + PostGIS 3.4 | Spatiotemporal event store |
| Cache/queue | Redis 7 | Pub/sub streaming, sweep coordination |
| ML inference | scikit-learn, ONNX Runtime | Isolation forest, OCSVM, autoencoder |
| AI accelerator | Hailo-8L (26 TOPS) | Edge inference on ARM64 |
| Correlation | HDBSCAN, NetworkX, NumPy | Spatial clustering, graph analysis |
| Orbital mechanics | SGP4, Skyfield, Astropy | ISS position, viewing geometry |
| Frontend | React 18, MapLibre GL, Zustand, D3 | Geospatial dashboard |
| SDR processing | NumPy, SigMF | PSD analysis, IQ archival |
| Container runtime | K3s (Kubernetes) | Cluster orchestration |
| Infrastructure | Helm, Docker buildx, WireGuard | Deployment, multi-arch builds, VPN |
| Firmware | Rust (ESP32-S3), MicroPython | Sensor data collection |

---

## Build Status

<!-- Replace with actual CI badges when configured -->
![Tests](https://img.shields.io/badge/tests-57%20SDR%20%2B%20unit-passing?color=22c55e)
![Python](https://img.shields.io/badge/python-3.11+-blue)
![Rust](https://img.shields.io/badge/rust-1.78+-orange)
![License](https://img.shields.io/badge/license-TBD-lightgrey)

---

## Reference Implementations

This project's architecture draws from three open-source reference implementations studied during design:

- **ShadowBroker** — Multi-source anomaly detection architecture. Informed the 6-layer pipeline design, the observation normalization schema, and the tiered alert system.
- **Crucix** — Source module pattern. Every data source is a standalone, testable unit with its own error handling. If one source fails, all others continue. This pattern is used across all 12 API source modules.
- **Ground Station** ([github.com/sgoudelis/ground-station](https://github.com/sgoudelis/ground-station)) — ISS pass computation and observation scheduling. Informed the orbital geometry processor, SGP4 integration, and the SigMF recording format for IQ data archival.

No code is derived from these projects. The architecture and patterns were reimplemented from scratch.

---

## Research Foundation

The WiFi CSI sensing subsystem builds on research into WiFi-based sensing, particularly "DensePose From WiFi" by Carnegie Mellon University ([arXiv:2301.00250](https://arxiv.org/abs/2301.00250)). Our implementation focuses on the signal processing layer — extracting CSI amplitude and phase from ESP32-S3 802.11n/ac frames — and applies it to three practical detection tasks: binary presence detection, motion anomaly detection via autoencoder, and environment fingerprinting via correlation-based change detection. We do not implement the DensePose body mesh reconstruction; our use of CSI data is for environmental sensing only.

---

## What This Project Is NOT

- **Not a weapon system or military tool.** This is a research/portfolio project.
- **Not a surveillance system.** No cameras, microphones, or personal data collection.
- **Not collecting classified data.** All data sources are public APIs and open datasets.
- **Not affiliated with any government or military organization.**
- **Not a production-ready product.** This is a technical demonstration of systems engineering.
- **Not attempting to replicate actual SIGINT capabilities.** The name reflects the multi-source fusion architecture pattern, not a claim of intelligence capability.

---

## License

TBD. Reference implementations studied carry varying licenses (AGPL-3.0, MIT, GPL-3.0). This repository contains no code derived from those projects. See [LICENSE](LICENSE) for details when published.

---

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

---

## Acknowledgments

**Reference implementations:** ShadowBroker, Crucix, Ground Station

**Research:** Carnegie Mellon University DensePose From WiFi team

**Open data sources:** [ACLED](https://acleddata.com), [GDELT](https://www.gdeltproject.org), [NASA FIRMS](https://firms.modaps.eosdis.nasa.gov), [CelesTrak](https://celestrak.org), [OpenSky Network](https://opensky-network.org), [AISStream](https://aisstream.io), [Safecast](https://safecast.org), [NOAA](https://www.weather.gov), [USGS Earthquake Hazards](https://earthquake.usgs.gov)

**Tools:** FastAPI, SQLAlchemy, MapLibre GL JS, scikit-learn, ONNX Runtime, K3s, Hailo AI
