# Orbital SIGINT — Data Dictionary

Complete field-level documentation for the v2 blueprint data model.
All tables use PostgreSQL 16 with PostGIS 3.4 extensions.

---

## Enum Types

### `source_type_enum`

Identifies the origin of an observation.

| Value | Category | Description |
|-------|----------|-------------|
| `rf_flipper` | Local sensor | Flipper Zero Sub-GHz RF capture |
| `wifi_csi` | Local sensor | ESP32-S3 WiFi Channel State Information |
| `historical_conflict` | Batch import | Historical event records (ACLED/GDELT archives) |
| `iss_ephemeris` | Orbital | ISS position/pass data from CelesTrak TLEs |
| `sdr_hackrf` | Local sensor | HackRF One wideband SDR captures |
| `sdr_kraken` | Local sensor | KrakenSDR 5-channel coherent captures |
| `api_acled` | API | Armed Conflict Location & Event Data |
| `api_gdelt` | API | Global Database of Events, Language, and Tone |
| `api_firms` | API | NASA Fire Information for Resource Management System |
| `api_adsb` | API | ADS-B aircraft surveillance (OpenSky Network) |
| `api_ais` | API | Automatic Identification System (maritime vessels) |
| `api_gps_jamming` | API | GPS jamming/spoofing detection reports |
| `api_radiation` | API | Gamma dose-rate readings (EURDEP, Safecast) |
| `api_noaa` | API | NOAA weather alerts, seismic, environmental |
| `api_external` | API | Configurable external API source |

### `alert_tier_enum`

Urgency classification for candidate events.

| Value | Description |
|-------|-------------|
| `flash` | Immediate attention — high confidence, multi-source corroboration |
| `priority` | Review within current session — elevated confidence or novel pattern |
| `routine` | Standard — logged for trend analysis, no immediate action |

### `event_status_enum`

Operator review lifecycle for candidate events.

| Value | Description |
|-------|-------------|
| `tentative` | Newly generated, awaiting operator review |
| `reviewed` | Operator has examined the evidence |
| `dismissed` | Determined to be false positive or non-actionable |
| `confirmed_historical_match` | Corroborated against historical reference data |

### `certainty_grade_enum`

Confidence in historical reference event provenance.

| Value | Description |
|-------|-------------|
| `confirmed` | Multiple independent sources confirm the event |
| `probable` | Strong evidence but not independently verified |
| `reported` | Single-source report, plausible but unconfirmed |
| `unverified` | Raw report, no verification attempted |

### `health_status_enum`

Sensor node operational status.

| Value | Description |
|-------|-------------|
| `online` | Node reporting heartbeats normally |
| `degraded` | Node responding but with errors or high latency |
| `offline` | No heartbeat received within timeout threshold |

---

## Table: `observations`

The universal data unit. Every sensor reading, API fetch result, or imported
record is normalized into an observation before storage.

| Column | Type | Nullable | Default | Constraints | Description |
|--------|------|----------|---------|-------------|-------------|
| `observation_id` | `UUID` | NO | `gen_random_uuid()` | PK | Unique identifier |
| `source_type` | `source_type_enum` | NO | — | Indexed | Origin classification |
| `source_name` | `VARCHAR(255)` | NO | — | — | Human-readable source name (e.g., "acled", "esp32-csi-01") |
| `timestamp_start` | `TIMESTAMPTZ` | NO | — | Indexed | When the observed event began |
| `timestamp_end` | `TIMESTAMPTZ` | YES | — | — | When the observed event ended (NULL if instantaneous) |
| `lat` | `FLOAT` | YES | — | — | WGS84 latitude in decimal degrees |
| `lon` | `FLOAT` | YES | — | — | WGS84 longitude in decimal degrees |
| `altitude_m` | `FLOAT` | YES | — | — | Altitude in meters above sea level |
| `geog` | `geometry(Point,4326)` | YES | — | GiST index | PostGIS point for spatial queries |
| `raw_payload_ref` | `VARCHAR(1024)` | YES | — | — | URI to raw data (S3, NFS path, etc.) |
| `signal_summary` | `JSONB` | YES | — | — | Source-specific signal metrics (see schema below) |
| `confidence_raw` | `FLOAT` | YES | — | CHECK 0.0-1.0 | Source-reported confidence |
| `metadata` | `JSONB` | YES | — | — | Source-specific additional fields |
| `sweep_id` | `VARCHAR(255)` | YES | — | Indexed | Ingestion sweep that produced this record |
| `ingested_at` | `TIMESTAMPTZ` | NO | `now()` | — | Server-side ingestion timestamp |

**Indexes:**
- `ix_observation_source_type` — B-tree on `source_type`
- `ix_observation_timestamp_start` — B-tree on `timestamp_start`
- `ix_observation_sweep_id` — B-tree on `sweep_id`
- `ix_observation_source_timestamp` — Composite B-tree on `(source_type, timestamp_start)`
- `ix_observation_geog_gist` — GiST spatial index on `geog`

### `signal_summary` JSONB Schema

Contents vary by `source_type`:

**WiFi CSI (`wifi_csi`):**
```json
{
  "num_subcarriers": 64,
  "rssi": -45,
  "noise_floor": -90,
  "amplitude_mean": 12.5,
  "amplitude_std": 3.2,
  "phase_std": 0.8
}
```

**Flipper Sub-GHz (`rf_flipper`):**
```json
{
  "frequency_hz": 433920000,
  "signal_strength_dbm": -65,
  "modulation": "AM"
}
```

**FIRMS Thermal (`api_firms`):**
```json
{
  "brightness_temp_k": 345.2,
  "frp_mw": 25.4,
  "instrument": "VIIRS",
  "daynight": "N"
}
```

### `metadata` JSONB Schema

**ACLED (`api_acled`):**
```json
{
  "acled_event_id": 12345,
  "event_type": "Explosions/Remote violence",
  "sub_event_type": "Shelling/artillery/missile attack",
  "actor1": "Military Forces of Russia",
  "fatalities": 0,
  "source": "Ukrainian Ministry of Defence"
}
```

### Example Record

```json
{
  "observation_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "source_type": "api_acled",
  "source_name": "acled",
  "timestamp_start": "2024-02-15T08:30:00Z",
  "timestamp_end": "2024-02-15T08:45:00Z",
  "lat": 50.4501,
  "lon": 30.5234,
  "altitude_m": null,
  "raw_payload_ref": "s3://orbital-raw/acled/2024/02/15/event_12345.json",
  "signal_summary": null,
  "confidence_raw": 0.85,
  "metadata": {"acled_event_id": 12345, "event_type": "Explosions/Remote violence"},
  "sweep_id": "sweep-20240215T083000Z-a1b2c3d4",
  "ingested_at": "2024-02-15T08:31:12Z"
}
```

---

## Table: `candidate_events`

Correlated, scored events produced by the inference and correlation engines.
Each event aggregates one or more observations and represents a detected anomaly.

| Column | Type | Nullable | Default | Constraints | Description |
|--------|------|----------|---------|-------------|-------------|
| `event_id` | `UUID` | NO | `gen_random_uuid()` | PK | Unique identifier |
| `event_type_candidate` | `VARCHAR(255)` | NO | — | — | Classification label (e.g., "missile_launch", "thermal_anomaly") |
| `alert_tier` | `alert_tier_enum` | NO | `'routine'` | Indexed | Urgency classification |
| `time_window_start` | `TIMESTAMPTZ` | NO | — | Indexed | Start of the correlated event window |
| `time_window_end` | `TIMESTAMPTZ` | NO | — | — | End of the correlated event window |
| `location_estimate` | `geometry(Point,4326)` | YES | — | GiST index | Best-estimate event location |
| `location_radius_m` | `FLOAT` | YES | — | — | Uncertainty radius in meters |
| `source_count` | `INTEGER` | NO | `1` | — | Number of distinct observations contributing |
| `domain_count` | `INTEGER` | NO | `1` | — | Number of distinct source domains contributing |
| `supporting_observations` | `UUID[]` | YES | — | — | Array of observation_ids that support this event |
| `confidence_score` | `FLOAT` | NO | — | CHECK 0.0-1.0 | Model-computed confidence |
| `model_version` | `VARCHAR(100)` | NO | — | — | Version of the inference model that scored this |
| `explanation_summary` | `TEXT` | YES | — | — | Human-readable one-line explanation |
| `explanation_detail` | `JSONB` | YES | — | — | Structured explanation for UI rendering |
| `status` | `event_status_enum` | NO | `'tentative'` | Indexed | Operator review status |
| `operator_notes` | `TEXT` | YES | — | — | Free-text operator annotations |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | — | Event creation timestamp |

**Indexes:**
- `ix_candidate_event_alert_tier` — B-tree on `alert_tier`
- `ix_candidate_event_time_start` — B-tree on `time_window_start`
- `ix_candidate_event_status` — B-tree on `status`
- `ix_candidate_event_location_gist` — GiST spatial index on `location_estimate`

### `explanation_detail` JSONB Schema

```json
{
  "acled_match": true,
  "firms_hotspot_count": 2,
  "adsb_diversion_detected": true,
  "iss_in_view": false,
  "contributing_sources": ["api_acled", "api_firms", "api_adsb"]
}
```

### Example Record

```json
{
  "event_id": "b2c3d4e5-f6a7-8901-bcde-f23456789012",
  "event_type_candidate": "missile_launch",
  "alert_tier": "priority",
  "time_window_start": "2024-02-15T08:28:00Z",
  "time_window_end": "2024-02-15T08:35:00Z",
  "location_radius_m": 5000.0,
  "source_count": 3,
  "domain_count": 2,
  "supporting_observations": ["a1b2...", "c3d4...", "e5f6..."],
  "confidence_score": 0.78,
  "model_version": "anomaly-v0.3.1",
  "explanation_summary": "Multi-source correlation: ACLED event + FIRMS thermal + ADS-B deviation",
  "status": "tentative",
  "created_at": "2024-02-15T08:31:45Z"
}
```

---

## Table: `feature_vectors`

Extracted feature representations linked to observations or events.
Used as input to ML models and for similarity search.

| Column | Type | Nullable | Default | Constraints | Description |
|--------|------|----------|---------|-------------|-------------|
| `feature_id` | `UUID` | NO | `gen_random_uuid()` | PK | Unique identifier |
| `observation_id` | `UUID` | YES | — | FK → observations, Indexed | Source observation |
| `event_id` | `UUID` | YES | — | FK → candidate_events, Indexed | Associated event |
| `feature_family` | `VARCHAR(100)` | NO | — | — | Feature category (e.g., "spectral", "temporal", "spatial") |
| `vector` | `FLOAT[]` | YES | — | — | Numeric feature vector |
| `structured_values` | `JSONB` | YES | — | — | Named feature key-value pairs |
| `extraction_method` | `VARCHAR(255)` | NO | — | — | Algorithm/model that produced this vector |
| `extracted_at` | `TIMESTAMPTZ` | NO | `now()` | — | Extraction timestamp |

**Relationships:**
- `observation_id` → `observations.observation_id` (many-to-one, ON DELETE SET NULL)
- `event_id` → `candidate_events.event_id` (many-to-one, ON DELETE SET NULL)

---

## Table: `historical_reference_events`

Ground truth dataset of known historical events used for model training,
validation, and ISS pass correlation analysis.

| Column | Type | Nullable | Default | Constraints | Description |
|--------|------|----------|---------|-------------|-------------|
| `reference_event_id` | `UUID` | NO | `gen_random_uuid()` | PK | Unique identifier |
| `event_label` | `VARCHAR(500)` | NO | — | — | Human-readable event description |
| `datetime` | `TIMESTAMPTZ` | NO | — | Indexed | When the event occurred |
| `location` | `geometry(Point,4326)` | YES | — | GiST index | Event location |
| `event_class` | `VARCHAR(100)` | NO | — | Indexed, CHECK | Event classification |
| `target_class` | `VARCHAR(100)` | YES | — | CHECK | Target type classification |
| `weapon_class` | `VARCHAR(100)` | YES | — | CHECK | Weapon type classification |
| `source_provenance` | `VARCHAR(255)` | NO | — | — | Dataset/source that provided this record |
| `certainty_grade` | `certainty_grade_enum` | NO | — | — | Confidence in the report |
| `iss_geometry` | `JSONB` | YES | — | — | Computed ISS pass geometry (see schema below) |
| `metadata` | `JSONB` | YES | — | — | Additional source-specific fields |

**CHECK constraints on `event_class`:** `missile_launch`, `missile_impact`, `airstrike`, `artillery`, `drone`, `explosion`, `fire`, `other`

**CHECK constraints on `target_class`:** `military`, `civilian_infra`, `dual_use`, `unknown`

**CHECK constraints on `weapon_class`:** `ballistic`, `cruise`, `hypersonic`, `rocket`, `artillery_shell`, `uav`, `unknown`

### `iss_geometry` JSONB Schema

Computed ISS pass geometry at the time of the historical event. Used to
determine whether the ISS was in a position to observe the event.

```json
{
  "iss_lat": 48.12,
  "iss_lon": 32.45,
  "iss_alt_km": 420.5,
  "slant_range_km": 312.7,
  "elevation_angle_deg": 42.3,
  "ground_track_dist_km": 285.1,
  "time_in_view_s": 180.0,
  "solar_elevation_deg": -12.5,
  "solar_angle_iss_deg": 45.2,
  "observability_score": 0.72,
  "sensor_footprint_km2": 150000.0
}
```

| Field | Type | Description |
|-------|------|-------------|
| `iss_lat` | float | ISS sub-satellite latitude at event time |
| `iss_lon` | float | ISS sub-satellite longitude at event time |
| `iss_alt_km` | float | ISS altitude in km |
| `slant_range_km` | float | Line-of-sight distance from ISS to event |
| `elevation_angle_deg` | float | Angle above horizon from event to ISS |
| `ground_track_dist_km` | float | Great-circle distance from ISS ground track to event |
| `time_in_view_s` | float | Duration the event location was in ISS field of view |
| `solar_elevation_deg` | float | Sun elevation at event location (negative = nighttime) |
| `solar_angle_iss_deg` | float | Angle between sun and ISS-event vector |
| `observability_score` | float | Composite score (0-1) indicating observation likelihood |
| `sensor_footprint_km2` | float | ISS sensor ground footprint area at this geometry |

### Example Record

```json
{
  "reference_event_id": "c3d4e5f6-a7b8-9012-cdef-345678901234",
  "event_label": "Missile strike on Kyiv energy infrastructure",
  "datetime": "2024-01-02T05:15:00Z",
  "event_class": "missile_impact",
  "target_class": "civilian_infra",
  "weapon_class": "cruise",
  "source_provenance": "acled_ukraine_2024",
  "certainty_grade": "confirmed",
  "iss_geometry": {
    "iss_lat": 48.12, "iss_lon": 32.45, "iss_alt_km": 420.5,
    "slant_range_km": 312.7, "elevation_angle_deg": 42.3,
    "ground_track_dist_km": 285.1, "time_in_view_s": 180.0,
    "solar_elevation_deg": -12.5, "solar_angle_iss_deg": 45.2,
    "observability_score": 0.72, "sensor_footprint_km2": 150000.0
  }
}
```

---

## Table: `sensor_nodes`

Registry of all hardware nodes in the cluster and their operational status.

| Column | Type | Nullable | Default | Constraints | Description |
|--------|------|----------|---------|-------------|-------------|
| `node_id` | `VARCHAR(100)` | NO | — | PK | Unique node identifier |
| `device_type` | `VARCHAR(50)` | NO | — | — | Hardware type (pi5, pi500, esp32s3, flipper_zero) |
| `hostname` | `VARCHAR(255)` | NO | — | — | Network hostname |
| `role` | `VARCHAR[]` | NO | — | — | Array of roles (ingestion, inference, storage, sensor, ui, gateway) |
| `health_status` | `health_status_enum` | NO | `'offline'` | CHECK | Current operational status |
| `last_heartbeat` | `TIMESTAMPTZ` | YES | — | — | Most recent heartbeat timestamp |
| `software_version` | `VARCHAR(100)` | YES | — | — | Running software version |

### Example Record

```json
{
  "node_id": "nexus-master",
  "device_type": "pi5",
  "hostname": "nexus-master",
  "role": ["ingestion", "storage"],
  "health_status": "online",
  "last_heartbeat": "2024-02-15T08:30:00Z",
  "software_version": "0.1.0"
}
```

---

## Table: `sweep_records`

Tracks each ingestion sweep cycle for auditing and delta computation.

| Column | Type | Nullable | Default | Constraints | Description |
|--------|------|----------|---------|-------------|-------------|
| `sweep_id` | `VARCHAR(255)` | NO | — | PK | Unique sweep identifier (timestamp + UUID) |
| `started_at` | `TIMESTAMPTZ` | NO | — | — | Sweep start time |
| `completed_at` | `TIMESTAMPTZ` | YES | — | — | Sweep completion time (NULL if in progress) |
| `sources_queried` | `VARCHAR[]` | NO | — | — | Source names that were queried |
| `sources_succeeded` | `VARCHAR[]` | YES | — | — | Sources that returned data successfully |
| `sources_failed` | `VARCHAR[]` | YES | — | — | Sources that encountered errors |
| `observation_count` | `INTEGER` | NO | `0` | — | Total observations ingested in this sweep |
| `metadata` | `JSONB` | YES | — | — | Additional sweep metadata |

### Example Record

```json
{
  "sweep_id": "sweep-20240215T083000Z-a1b2c3d4",
  "started_at": "2024-02-15T08:30:00Z",
  "completed_at": "2024-02-15T08:31:15Z",
  "sources_queried": ["acled", "gdelt", "firms", "opensky"],
  "sources_succeeded": ["acled", "firms"],
  "sources_failed": ["gdelt", "opensky"],
  "observation_count": 42,
  "metadata": {"trigger": "scheduled", "interval_s": 900}
}
```
