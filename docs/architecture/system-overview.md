# Orbital SIGINT — System Architecture Overview

## 6-Layer Pipeline Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│  Layer F: ORCHESTRATION                                             │
│  Sweep scheduling · Cluster health · Replay · Redis pub/sub         │
│  Deploy: nexus-master (K3s)                                         │
├─────────────────────────────────────────────────────────────────────┤
│  Layer E: INTERFACE                                                 │
│  FastAPI REST API · WebSocket feeds · MapLibre GL dashboard          │
│  Deploy: nexus-admin (Pi 500)                                       │
├─────────────────────────────────────────────────────────────────────┤
│  Layer D: INFERENCE                                                 │
│  Anomaly detection · Classification · Confidence scoring · ONNX/HEF │
│  Deploy: nexus-ai (Hailo-8L), nexus-ai2 (Hailo-10H)                │
├─────────────────────────────────────────────────────────────────────┤
│  Layer C: EVENT STORE                                               │
│  PostgreSQL + PostGIS · Observations · Events · History · Sweeps    │
│  Deploy: nexus-master (NVMe)                                        │
├─────────────────────────────────────────────────────────────────────┤
│  Layer B: NORMALIZATION                                             │
│  Feature extraction · Orbital geometry · Coordinate transforms      │
│  Deploy: nexus-master                                               │
├─────────────────────────────────────────────────────────────────────┤
│  Layer A: INGESTION                                                 │
│  UDP/serial receivers · API polling · Source modules                 │
│  Deploy: nexus-master (Rust edge), all nodes (Python sources)       │
└─────────────────────────────────────────────────────────────────────┘
```

## Data Flow

```
  ESP32-S3 (x4)          Flipper Zero         API Sources (10+)
       │                      │                      │
       │ UDP :5005            │ Serial               │ HTTPS
       ▼                      ▼                      ▼
  ┌──────────────────────────────────────────────────────────────┐
  │  INGESTION (Layer A)                                         │
  │  Rust binary: CSI receiver, Flipper receiver                 │
  │  Python: SweepOrchestrator → BaseSource.fetch()              │
  └──────────────┬───────────────────────────────┬───────────────┘
                 │                               │
                 │ Redis pub/sub                  │ Direct insert
                 │ observations:{source_type}     │
                 ▼                               ▼
  ┌──────────────────────────────────────────────────────────────┐
  │  NORMALIZATION (Layer B)                                      │
  │  Feature extraction · SGP4/Skyfield orbital geometry          │
  │  Coordinate transforms · Signal processing                    │
  └──────────────────────────┬───────────────────────────────────┘
                             │
                             │ ObservationCreate → DB insert
                             ▼
  ┌──────────────────────────────────────────────────────────────┐
  │  EVENT STORE (Layer C)                                       │
  │  PostgreSQL 16 + PostGIS 3.4                                 │
  │  Tables: observations, candidate_events, feature_vectors,    │
  │          historical_reference_events, sensor_nodes,           │
  │          sweep_records                                        │
  └──────────────────────────┬───────────────────────────────────┘
                             │
                             │ New observations trigger
                             ▼
  ┌──────────────────────────────────────────────────────────────┐
  │  INFERENCE (Layer D)                                         │
  │  Anomaly detection (isolation forest, autoencoder)           │
  │  Classification (event type, weapon class)                   │
  │  Spatiotemporal correlation & scoring                        │
  │  ONNX Runtime / Hailo HEF accelerated                       │
  └──────────────────────────┬───────────────────────────────────┘
                             │
                             │ CandidateEvent → DB insert
                             │ Redis PUBLISH alerts:{tier}
                             ▼
  ┌──────────────────────────────────────────────────────────────┐
  │  INTERFACE (Layer E)                                         │
  │  FastAPI :8768 → REST + WebSocket                            │
  │  MapLibre GL dashboard (browser)                             │
  │  Operator review, notes, status updates                      │
  └──────────────────────────────────────────────────────────────┘
```

## Network Topology

### VLANs

| VLAN | Subnet | Purpose |
|------|--------|---------|
| VLAN 20 | 10.0.20.0/24 | Cluster backbone (Pi nodes, services) |
| VLAN 30 | 10.0.30.0/24 | Development workstations |

### Node IP Assignments

| IP | Node | Services |
|----|------|----------|
| 10.0.20.3 | nexus-master | PostgreSQL :5432, Redis :6379, Ingestion UDP :5005/:5006, K3s control |
| 10.0.20.4 | nexus-ai | Inference :8501 |
| 10.0.20.5 | nexus-ai2 | Inference :8502 |
| 10.0.20.10 | nexus-admin | API :8768, Dashboard :3000 |
| 10.0.20.11 | nexus-storage | NFS exports |

### K3s NodePort Services (Development Access)

| Service | NodePort | Internal Port |
|---------|----------|---------------|
| PostgreSQL | 30432 | 5432 |
| Redis | 30379 | 6379 |

## Service Communication Patterns

### Redis Pub/Sub Channels

| Channel | Publisher | Subscriber | Payload |
|---------|-----------|------------|---------|
| `observations:wifi_csi` | Rust ingestion | Normalization | Observation JSON |
| `observations:rf_flipper` | Rust ingestion | Normalization | Observation JSON |
| `alerts:flash` | Inference | API/WebSocket | CandidateEvent JSON |
| `alerts:priority` | Inference | API/WebSocket | CandidateEvent JSON |
| `sweeps:status` | SweepOrchestrator | Dashboard | SweepResult JSON |

### REST API

| Endpoint Group | Base Path | Consumer |
|---------------|-----------|----------|
| Observations | `/api/v1/observations` | Dashboard, sources |
| Events | `/api/v1/events` | Dashboard, operators |
| Historical | `/api/v1/historical` | Research tools |
| Nodes | `/api/v1/nodes` | Health monitor |
| Sweeps | `/api/v1/sweeps` | Dashboard, scheduler |
| Health | `/api/v1/health` | K8s probes, monitoring |

### Binary Protocols

| Protocol | Transport | Endpoint | Format |
|----------|-----------|----------|--------|
| CSI data | UDP :5005 | Ingestion | Custom binary (magic + payload + CRC32) |
| Control | TCP :5006 | Ingestion | Text commands (PING, STATUS, HEALTH) |
| Flipper | Serial | Ingestion | KISS-framed JSON |

## Technology Decision Rationale

| Decision | Rationale |
|----------|-----------|
| **Rust for ingestion** | Zero-copy UDP parsing, sub-millisecond latency for real-time CSI streams. Python would add unnecessary GC pauses. |
| **Python for everything else** | ML ecosystem (PyTorch, scikit-learn), rapid API development (FastAPI), source module flexibility. |
| **PostgreSQL + PostGIS** | Spatial queries (ST_DWithin, ST_Distance) are core to correlation. No other DB combines relational integrity with GIS natively. |
| **Redis for pub/sub** | Decouples ingestion from processing. Observations can be consumed by multiple subscribers without polling. |
| **K3s over full K8s** | Lightweight enough for Raspberry Pi. Same API surface, fraction of the memory footprint. |
| **Hailo-8L over GPU** | 13 TOPS in 1.5W. The entire Pi cluster draws under 100W. No GPU power/cooling budget. |
| **ONNX as model format** | Portable across Hailo (via DFC compiler), CPU (onnxruntime), and future accelerators. |
| **Crucix source pattern** | Each source is independent, testable, and fail-safe. One broken API never crashes the sweep. |
| **Alembic for migrations** | Autogenerate from ORM models, version-controlled schema evolution, async PostgreSQL support. |
| **MapLibre GL over Leaflet** | WebGL-accelerated rendering for thousands of observations. Free, no token required. |
