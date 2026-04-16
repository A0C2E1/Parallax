# API Reference

**Base URL:** `http://<nexus-admin-ip>:8768`
**Interactive Docs:** `/docs` (Swagger UI) | `/redoc` (ReDoc)

## Authentication

No authentication required (internal VLAN network only). For production internet exposure, add API key middleware via FastAPI `Depends`.

## Rate Limits

No rate limits on the API itself. External data source APIs (ACLED, FIRMS, OpenSky) have their own rate limits handled automatically by the sweep runner.

---

## Observations

Raw data records from 15+ source types, ingested every 15-minute sweep cycle.

| Method | Endpoint | Summary |
|--------|----------|---------|
| `GET` | `/api/v1/observations` | List observations with filters |
| `GET` | `/api/v1/observations/{id}` | Get single observation |
| `POST` | `/api/v1/observations` | Create observation (ingestion) |
| `WS` | `/api/v1/observations/stream` | WebSocket live feed |

### Query Parameters (GET /)

| Parameter | Type | Description |
|-----------|------|-------------|
| `source_type` | string | Filter by source: `api_acled`, `wifi_csi`, `sdr_hackrf`, etc. |
| `time_start` | datetime | ISO 8601 start time |
| `time_end` | datetime | ISO 8601 end time |
| `min_lat`, `max_lat`, `min_lon`, `max_lon` | float | Geographic bounding box |
| `sweep_id` | string | Filter by sweep cycle ID |
| `limit` | int | Max results (1-5000, default 500) |
| `offset` | int | Pagination offset |

### Response Headers

- `X-Total-Count` — total matching observations (for pagination)

---

## Candidate Events

Fused hypotheses from rules engine, ML anomaly detection, and correlation analysis.

| Method | Endpoint | Summary |
|--------|----------|---------|
| `GET` | `/api/v1/events` | List events with filters |
| `GET` | `/api/v1/events/{id}` | Get event with evidence |
| `PATCH` | `/api/v1/events/{id}/status` | Update review status |
| `PATCH` | `/api/v1/events/{id}/notes` | Update operator notes |

### Alert Tiers

| Tier | Color | Confidence | Description |
|------|-------|-----------|-------------|
| `flash` | Red | >0.85 | Multi-domain correlation. Immediate review. |
| `priority` | Yellow | >0.70 | Strong single-domain or moderate cross-domain. |
| `routine` | Blue | >threshold | Single source, low-moderate confidence. |

### Event Statuses

`tentative` → `reviewed` → `confirmed_historical_match` or `dismissed`

---

## Historical Reference Events

Ground truth dataset for model training and replay evaluation.

| Method | Endpoint | Summary |
|--------|----------|---------|
| `GET` | `/api/v1/historical` | List with filters |
| `GET` | `/api/v1/historical/{id}` | Get with ISS geometry |
| `POST` | `/api/v1/historical/import` | Import CSV/JSON dataset |

### Import Formats

- `acled_csv` — ACLED armed conflict export
- `kaggle_missile` — Kaggle Ukraine missile dataset
- `sipri` — SIPRI arms trade data
- `generic_csv` — Any CSV with lat, lon, datetime, event_class columns

---

## GeoJSON (Map-Optimized)

Server-side geometry construction via raw SQL for minimal latency. Returns `application/geo+json`.

| Method | Endpoint | Summary |
|--------|----------|---------|
| `GET` | `/api/v1/geojson/observations` | Observations as FeatureCollection |
| `GET` | `/api/v1/geojson/events` | Events with alert-tier colors |
| `GET` | `/api/v1/geojson/historical` | Historical with observability colors |
| `GET` | `/api/v1/geojson/iss-track` | ISS ground track LineString |
| `GET` | `/api/v1/geojson/heatmap/thermal` | FIRMS FRP-weighted heatmap |

### Response Headers

- `X-Feature-Count` — number of GeoJSON features
- `X-Query-Ms` — server-side query time in milliseconds
- `Cache-Control: max-age=30`

---

## Rules Engine

10 deterministic cross-domain rules evaluated every sweep.

| Method | Endpoint | Summary |
|--------|----------|---------|
| `GET` | `/api/v1/rules` | List all rules |
| `GET` | `/api/v1/rules/stats` | Latest evaluation statistics |
| `POST` | `/api/v1/rules/{id}/toggle` | Enable/disable a rule |
| `GET` | `/api/v1/rules/delta/latest` | Latest sweep delta |

---

## Correlation

HDBSCAN clustering + Bayesian fusion + graph-based cross-domain linking.

| Method | Endpoint | Summary |
|--------|----------|---------|
| `GET` | `/api/v1/correlation/clusters` | Spatiotemporal clusters |
| `GET` | `/api/v1/correlation/graph/stats` | Graph analysis statistics |
| `GET` | `/api/v1/correlation/graph/groups` | Linked event groups |
| `POST` | `/api/v1/correlation/analyze` | Trigger analysis (background) |

---

## WiFi CSI Intelligence

ESP32-S3 channel state information: presence, motion, environment fingerprinting.

| Method | Endpoint | Summary |
|--------|----------|---------|
| `GET` | `/api/v1/csi/status` | All node intelligence scores |
| `GET` | `/api/v1/csi/history/{node_id}` | Score time-series |
| `GET` | `/api/v1/csi/baseline/{node_id}` | Environment baseline vector |
| `POST` | `/api/v1/csi/baseline/{node_id}/reset` | Reset baseline |

---

## SDR (Software-Defined Radio)

HackRF One spectrum capture, KrakenSDR direction finding, orchestrator management.

| Method | Endpoint | Summary |
|--------|----------|---------|
| `GET` | `/api/v1/sdr/status` | Orchestrator status |
| `GET` | `/api/v1/sdr/spectrum` | Latest PSD data |
| `GET` | `/api/v1/sdr/recordings` | SigMF recording list |
| `GET` | `/api/v1/sdr/bearings` | KrakenSDR bearings |
| `POST` | `/api/v1/sdr/capture` | Schedule manual capture |

---

## Sweeps

Ingestion cycle management (15-minute default interval).

| Method | Endpoint | Summary |
|--------|----------|---------|
| `GET` | `/api/v1/sweeps` | List recent sweeps |
| `GET` | `/api/v1/sweeps/{id}` | Sweep detail |
| `GET` | `/api/v1/sweeps/{id}/delta` | Cross-sweep delta |
| `POST` | `/api/v1/sweeps/trigger` | Trigger manual sweep |

---

## Sensor Nodes

Pi 5 cluster node health tracking.

| Method | Endpoint | Summary |
|--------|----------|---------|
| `GET` | `/api/v1/nodes` | List all nodes |
| `GET` | `/api/v1/nodes/{id}` | Get node detail |
| `POST` | `/api/v1/nodes/{id}/heartbeat` | Receive heartbeat |

---

## ML Models

Model registry and inference service management.

| Method | Endpoint | Summary |
|--------|----------|---------|
| `GET` | `/api/v1/models` | List all models |
| `GET` | `/api/v1/models/active` | Active (deployed) models |
| `GET` | `/api/v1/models/inference/health` | Inference service health |
| `GET` | `/api/v1/models/{id}` | Model detail |
| `POST` | `/api/v1/models/{id}/deploy` | Deploy model |
| `POST` | `/api/v1/models/{id}/retire` | Retire model |

---

## Evaluation

System performance evaluation against historical ground truth.

| Method | Endpoint | Summary |
|--------|----------|---------|
| `GET` | `/api/v1/evaluation/latest` | Latest evaluation metrics |
| `GET` | `/api/v1/evaluation/history` | Past evaluation runs |
| `GET` | `/api/v1/evaluation/{run_id}` | Full metrics for a run |
| `POST` | `/api/v1/evaluation/run` | Trigger evaluation (background) |
| `GET` | `/api/v1/evaluation/performance/history` | Performance over time |
| `GET` | `/api/v1/evaluation/performance/trend` | Single metric trend |
| `GET` | `/api/v1/evaluation/performance/compare` | Compare two versions |

---

## Health

System health probes and cluster monitoring.

| Method | Endpoint | Summary |
|--------|----------|---------|
| `GET` | `/health` | Root health (K8s probes) |
| `GET` | `/api/v1/health` | System health overview |
| `GET` | `/api/v1/health/db` | Database latency probe |
| `GET` | `/api/v1/health/redis` | Redis latency probe |
| `GET` | `/api/v1/health/latency` | Pipeline latency stats |
| `GET` | `/api/v1/health/cluster` | Full cluster status |

---

## WebSocket Protocol

### Live Observation Stream

```
ws://<host>:8768/api/v1/observations/stream
ws://<host>:8768/api/v1/observations/stream?source_type=wifi_csi
```

Messages are JSON-encoded `ObservationRead` objects:

```json
{
  "observation_id": "uuid",
  "source_type": "wifi_csi",
  "source_name": "esp32_csi",
  "timestamp_start": "2024-06-01T12:00:00Z",
  "lat": 33.5,
  "lon": 35.5,
  "signal_summary": { ... },
  "confidence_raw": 0.85
}
```

The server subscribes to Redis pub/sub channel `observations:live` and forwards matching messages. Optional `source_type` query parameter filters the stream.

---

## Source Types

| Source Type | Domain | Auth Required | Sweep Source |
|-------------|--------|---------------|-------------|
| `rf_flipper` | RF | No (hardware) | Live (Redis) |
| `wifi_csi` | WiFi | No (hardware) | Live (Redis) |
| `sdr_hackrf` | RF | No (hardware) | Sweep |
| `sdr_kraken` | RF | No (hardware) | Sweep |
| `api_acled` | Conflict | Yes (API key) | Sweep |
| `api_gdelt` | OSINT | No | Sweep |
| `api_firms` | Thermal | Yes (MAP_KEY) | Sweep |
| `api_adsb` | Aviation | Optional | Sweep |
| `iss_ephemeris` | Orbital | No | Sweep |
| `api_ais` | Maritime | Yes (API key) | Sweep |
| `api_gps_jamming` | RF | Derived | Sweep |
| `api_radiation` | Nuclear | No | Sweep |
| `api_noaa` | Seismic | No | Sweep |
| `historical_conflict` | Reference | N/A | Import |
| `api_external` | Generic | Varies | Sweep |

---

## Error Responses

All errors follow the standard FastAPI format:

```json
{
  "detail": "Observation not found"
}
```

| Code | Meaning |
|------|---------|
| 200 | Success |
| 201 | Created |
| 202 | Accepted (background task started) |
| 404 | Resource not found |
| 422 | Validation error (invalid parameters) |
| 500 | Internal server error |
