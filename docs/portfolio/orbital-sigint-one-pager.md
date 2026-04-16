# ORBITAL SIGINT SYSTEMS

**Distributed Multi-Source Anomaly Detection & Event Correlation Platform**

[Author Name] | 2026 | [github.com/placeholder/orbital-sigint](https://github.com/placeholder/orbital-sigint)

---

## What It Does

Fuses data from **15+ independent source types** — local RF sensors, satellite thermal detection, armed conflict databases, flight tracking, maritime monitoring, orbital telemetry, radiation networks — into scored, explainable intelligence events. Runs on a **5-node Raspberry Pi 5 cluster** with Hailo-8L AI accelerators (26 TOPS edge inference). Research-grade anomaly detection and event correlation platform.

## Architecture

6-layer pipeline: **Ingestion** (Rust UDP/serial + 12 async Python API modules) → **Normalization** (RF features, ISS orbital geometry) → **Event Store** (PostgreSQL+PostGIS, Redis, NFS) → **Inference** (10 rules + 3 ML models + HDBSCAN correlation) → **Interface** (FastAPI + MapLibre GL dashboard) → **Orchestration** (K3s, Helm, WireGuard mesh)

## Key Capabilities

- Multi-source anomaly detection with cross-domain correlation (conflict + thermal + flight + maritime)
- ISS orbital observability modeling — SGP4 geometry with 11-field viewing analysis
- WiFi CSI presence detection, motion anomaly, and environment fingerprinting (ESP32-S3)
- Real-time MapLibre GL dark-ops dashboard with timeline replay and evidence panels
- FLASH / PRIORITY / ROUTINE alert tiering with full explainability chains
- Historical replay evaluation with measured detection rate, precision, F1, and confidence calibration
- SDR pipeline: SigMF IQ archival, RF feature extraction, KrakenSDR direction finding
- Edge ML inference on Hailo-8L (isolation forest + OCSVM + autoencoder ensemble, ONNX)
- 50+ API endpoints with comprehensive OpenAPI documentation

## Analytics Pipeline

| Stage | Method | Details |
|-------|--------|---------|
| 1. Rules | 10 deterministic rules | Cross-domain proximity, source agreement, GPS jamming, rate spikes |
| 2. ML Anomaly | IF + OCSVM + AE ensemble | Weighted fusion (0.40 + 0.35 + 0.25) → tier mapping |
| 3. CSI Intel | 3-tier WiFi sensing | Presence, motion anomaly, environment fingerprint |
| 4. Correlation | HDBSCAN + Bayesian + Graph | Spatial clustering, confidence fusion, cross-domain linking |

## Evaluation Metrics

| Metric | Value |
|--------|-------|
| Detection Rate | *Measured via replay* |
| Precision | *Measured via replay* |
| F1 Score | *Measured via replay* |
| False Positive Rate | *Measured via replay* |

*Evaluated against historical ground truth (ACLED, Kaggle) via replay framework*

## Hardware

| Node | Role |
|------|------|
| nexus-master | K3s server, PostgreSQL, Redis, Rust ingestion |
| nexus-ai | Hailo-8L inference (26 TOPS) |
| nexus-ai2 | Overflow inference, Ollama |
| nexus-storage | NFS server, 1.8TB IQ archive |
| nexus-admin | API, dashboard, sweep runner |

\+ 4x ESP32-S3 (WiFi CSI) + Flipper Zero (433MHz RF) — **Total: ~$2,000**

## Data Sources

ACLED (conflict) | GDELT (news) | NASA FIRMS (thermal) | CelesTrak (orbital) | OpenSky (ADS-B) | AIS (maritime) | Safecast (radiation) | NOAA/USGS (seismic) | GPS jamming (derived) | WiFi CSI (ESP32) | 433MHz RF (Flipper) | HackRF SDR | KrakenSDR DF

## Technology

Rust | Python 3.11 | FastAPI | PostgreSQL+PostGIS | Redis | React 18 | MapLibre GL | scikit-learn | ONNX Runtime | K3s | Helm | Docker | WireGuard | Hailo-8L | SGP4 | SigMF

## Key Numbers

| | | | |
|---|---|---|---|
| **15** source types | **50+** API endpoints | **10** deterministic rules | **5** Pi 5 nodes |
| **3** ML model types | **100+** automated tests | **26** TOPS edge AI | **~$2K** total cost |

---

*Research-grade portfolio project. Not a product. Not a defense system.*
