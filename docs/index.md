# Orbital SIGINT Systems

**Distributed Multi-Source Anomaly Detection & Event Correlation Platform**

Orbital SIGINT Systems fuses data from local RF sensors, WiFi Channel State Information,
historical conflict databases, satellite thermal detection, flight tracking, maritime monitoring,
radiation sensors, and public orbital telemetry into scored, explainable intelligence events.
The system runs on a 5-node Raspberry Pi K3s cluster with Hailo AI accelerators for edge inference.

!!! note "Portfolio Project"
    This is a research-grade technical demonstration, not a product or defense system.
    All data sources are public APIs and open datasets.

## Quick Links

| Topic | Link |
|-------|------|
| Architecture | [System Overview](architecture/system-overview.md) |
| API | [API Reference](api/api-reference.md) (50+ endpoints) |
| Data Model | [Data Dictionary](data-schemas/data-dictionary.md) |
| Deployment | [Deployment Guide](architecture/deployment-guide.md) |
| Analytics | [Rules Engine](analytics/rules-engine.md) / [Anomaly Detection](analytics/anomaly-detection.md) / [Correlation](analytics/correlation-engine.md) |
| Evaluation | [Case Studies](evaluation/case-studies.md) |

## What This Project Demonstrates

- **Distributed systems** — 5-node K3s cluster with defined service roles per node
- **Data engineering** — 15+ heterogeneous sources through a unified schema
- **ML deployment** — Training on GPU workstation, edge inference on Hailo accelerators
- **Geospatial analytics** — PostGIS spatial queries, orbital mechanics, ISS geometry
- **Full-stack development** — Rust edge services, Python ML/API, React dashboard
- **Systems engineering** — End-to-end from sensor to dashboard with measured evaluation

## Architecture

```mermaid
graph LR
    A["15+ Sources"] --> B["Normalization"]
    B --> C["PostgreSQL + PostGIS"]
    C --> D["Rules + ML + Correlation"]
    D --> E["MapLibre Dashboard"]
    F["K3s + WireGuard"] -.-> B & C & D & E
```

See [full architecture documentation](architecture/system-overview.md) and [Mermaid diagrams](https://github.com/placeholder/orbital-sigint/tree/main/docs/architecture/diagrams).

## Status

| Phase | Description | Status |
|-------|-------------|--------|
| 0 | Schema + Infrastructure | Complete |
| 1 | Historical Replay Platform | Complete |
| 2 | Anomaly Detection | Complete |
| 3 | Live Sensor Integration | Complete |
| 4 | WiFi CSI Intelligence | Complete |
| 5 | Correlation Engine | Complete |
| 6 | SDR Integration | Ready (synthetic mode) |
| 7 | Polish + Documentation | In Progress |
