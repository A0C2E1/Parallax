# WiFi CSI Intelligence

Three-tier indoor sensing using 802.11n/ac Channel State Information from ESP32-S3 sensors.

## Research Foundation

Based on research into WiFi-based sensing, particularly "DensePose From WiFi" (Carnegie Mellon University, [arXiv:2301.00250](https://arxiv.org/abs/2301.00250)). Our implementation uses the signal processing layer — CSI amplitude and phase extraction — for environmental sensing only. We do not implement body pose estimation.

## Architecture

```mermaid
graph TB
    ESP["ESP32-S3 x4<br/>802.11n/ac CSI"] -->|UDP :5005| ING["Rust Ingestion"]
    ING -->|Redis pub/sub| PIPE["CSI Pipeline"]
    PIPE --> T1["Tier 1: Presence"]
    PIPE --> T2["Tier 2: Motion"]
    PIPE --> T3["Tier 3: Fingerprint"]
    T1 & T2 & T3 --> DB["PostgreSQL"]
    T1 & T2 & T3 --> DASH["Dashboard"]
```

## CSI Feature Families

Each CSI frame provides amplitude and phase data across ~52 OFDM subcarriers:

| Feature | Extraction | Use |
|---------|-----------|-----|
| Subcarrier amplitudes | Raw `|H(f)|` per subcarrier | Presence, fingerprint |
| Amplitude variance | Sliding window variance | Motion detection |
| Phase difference | Δφ between adjacent subcarriers | Direction estimation |
| Temporal variance | Frame-to-frame amplitude change | Activity level |
| Spectral features | FFT of amplitude time-series | Periodic motion |
| Statistical moments | Mean, std, skewness, kurtosis | General classification |

## Tier 1: Presence Detection

**Goal:** Binary classification — is a person present in the sensing area?

- **Method:** Gradient boosting classifier on amplitude variance features
- **Input:** 10-second sliding window of CSI amplitude variance across subcarriers
- **Output:** `present: bool`, `probability: float (0-1)`
- **Training:** Collect CSI data with labeled presence/absence intervals
- **Latency:** <1 second (runs on every CSI frame batch)

## Tier 2: Motion Anomaly Detection

**Goal:** Detect unusual motion patterns that deviate from learned baseline.

- **Method:** Autoencoder trained on normal motion patterns
- **Input:** 30-second windows of temporal CSI features (amplitude variance, spectral energy)
- **Output:** `is_anomalous: bool`, `is_extreme: bool`, `reconstruction_error: float`
- **Threshold:** Anomalous if reconstruction error > 2σ from training mean; extreme if > 3σ
- **Use case:** Detects unexpected activity, falls, or environmental disturbances

## Tier 3: Environment Fingerprinting

**Goal:** Detect physical environment changes (furniture moved, wall added, new object).

- **Method:** Correlation-based comparison against a stored baseline vector
- **Input:** Time-averaged CSI amplitude profile (mean of 100+ frames)
- **Output:** `environment_changed: bool`, `score: float (0-1)`
- **Baseline:** Established during deployment by collecting 5 minutes of stable CSI data
- **Threshold:** Changed if correlation score drops below 0.85
- **Persistence:** Baseline stored as `.npy` file on NFS, resettable via API

## Training Data Collection

```bash
# On each ESP32-S3 node, CSI data flows automatically via UDP to the ingestion service.
# Label collection intervals:

# 1. Presence: log activity periods
python scripts/training/collect_csi_labels.py --node esp32-csi-01 --label present --duration 300

# 2. Baseline: collect stable environment fingerprint
curl -X POST http://localhost:8768/api/v1/csi/baseline/esp32-csi-01/reset
# Wait 5 minutes for new baseline to accumulate
```

## Dashboard Visualization

The CSI Status Panel in the sidebar shows:

- **Compact mode:** Status dots per node (green=normal, amber=presence, red=anomaly)
- **Expanded mode:** Detail cards with probability bars and Tier 1/2/3 indicators
- **Map overlay:** CSI Heatmap layer showing sensing zones with color-coded status

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/v1/csi/status` | All node intelligence scores |
| `GET` | `/api/v1/csi/history/{node_id}` | Score time-series (up to 60 min) |
| `GET` | `/api/v1/csi/baseline/{node_id}` | Current baseline vector |
| `POST` | `/api/v1/csi/baseline/{node_id}/reset` | Reset baseline |
