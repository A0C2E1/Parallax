# Correlation Engine

Three-stage spatiotemporal correlation: HDBSCAN density clustering, Bayesian confidence fusion, and graph-based cross-domain event linking.

## Architecture

```mermaid
graph LR
    OBS["Observations<br/>(48h window)"] --> SCALE["Feature Scaling<br/>space + time"]
    SCALE --> HDB["HDBSCAN<br/>Density Clustering"]
    HDB --> BAY["Bayesian<br/>Confidence Fusion"]
    BAY --> GR["Graph<br/>Cross-Domain Linking"]
    GR --> CE["Correlated Events"]
```

**Module:** `services/correlation/pipeline.py`
**Schedule:** Every 4th sweep cycle (default, configurable via `CORRELATION_INTERVAL_SWEEPS`)

## Stage 1: HDBSCAN Clustering

Density-based clustering in scaled spatiotemporal space.

**Input:** Observations from the lookback window (default 48 hours) with geographic coordinates.

**Feature space:**

| Feature | Scale Factor | Source |
|---------|-------------|--------|
| Latitude | 1 / spatial_scale_km | Observation `lat` |
| Longitude | cos(lat) / spatial_scale_km | Observation `lon` |
| Time | 1 / time_scale_hours | `timestamp_start` |

**Parameters:**

| Parameter | Default | Description |
|-----------|---------|-------------|
| `min_cluster_size` | 3 | Minimum observations to form a cluster |
| `time_scale_hours` | 24 | Temporal scaling factor |
| `spatial_scale_km` | 100 | Spatial scaling factor |

**Output:** Clusters with:
- `cluster_id`, `center_lat`, `center_lon`
- `source_types`, `domains` (unique domains present)
- `cluster_quality` (0-1, based on DBCV or silhouette)
- `spatial_radius_km`

## Stage 2: Bayesian Confidence Fusion

Updates confidence estimates across observations within each cluster using Bayesian updating.

**Method:** For each cluster, compute a posterior confidence by treating each source's confidence as an independent observation:

```
posterior = prior × likelihood(observation_1) × likelihood(observation_2) × ...
```

Where likelihood is derived from the source's `confidence_raw` and the spatial/temporal proximity to the cluster center.

**Output per cluster:**
- `bayesian_posterior` (0-1) — fused confidence accounting for multi-source agreement
- Cross-source clusters naturally achieve higher posteriors

## Stage 3: Graph-Based Event Linking

Constructs a graph where nodes are observations and edges represent relationships.

**Edge types:**

| Edge Type | Condition | Weight |
|-----------|-----------|--------|
| Spatial | Distance < `graph_spatial_km` | 1 / distance |
| Temporal | Time delta < threshold | 1 / time_delta |
| Semantic | Same event type or actor | Fixed weight |
| Cross-domain | Different source type | Bonus weight |

**Parameters:**

| Parameter | Default | Description |
|-----------|---------|-------------|
| `graph_spatial_km` | 50 | Max distance for spatial edges |

**Analysis:**
- Connected components → event groups
- Groups spanning multiple domains get confidence boost
- Group metrics: observation count, domain count, spatial extent, time span, link count

## Quality Scoring

Cluster quality determines whether a candidate event is created:

| Quality | Criteria | Action |
|---------|----------|--------|
| > 0.7 | Multi-domain, tight spatial, high posterior | → FLASH event |
| > 0.4 | Multi-source or strong single domain | → PRIORITY event |
| > 0.2 | Moderate clustering with evidence | → ROUTINE event |
| <= 0.2 | Weak or single-observation | Discarded |

## Configuration

Environment variables (via `.env` or Helm values):

```
CORRELATION_INTERVAL_SWEEPS=4    # Run every 4th sweep
CORR_MIN_CLUSTER=3               # Minimum cluster size
CORR_TIME_SCALE_HOURS=24         # Temporal scale factor
CORR_SPATIAL_SCALE_KM=100        # Spatial scale factor
CORR_GRAPH_SPATIAL_KM=50         # Graph edge distance threshold
CORR_WINDOW_HOURS=48             # Observation lookback window
```

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/v1/correlation/clusters` | List spatiotemporal clusters |
| `GET` | `/api/v1/correlation/graph/stats` | Graph node/edge/component counts |
| `GET` | `/api/v1/correlation/graph/groups` | Linked event groups |
| `POST` | `/api/v1/correlation/analyze` | Trigger on-demand analysis |

## Example

Three observations within 50 km and 6 hours:
1. ACLED conflict event in Kharkiv (confidence 0.8)
2. FIRMS thermal detection 28 km away (confidence 0.7)
3. GDELT news article geolocated 15 km away (confidence 0.5)

**HDBSCAN:** Clusters all three (min_cluster_size=3 met).
**Bayesian:** Posterior = 0.88 (three independent sources agreeing).
**Graph:** Three nodes with spatial + temporal + cross-domain edges. Single connected component.
**Result:** FLASH candidate event with confidence 0.88 and explanation citing all three sources.
