# Anomaly Detection

Three-model ensemble for unsupervised anomaly detection on observations.

## Architecture

```mermaid
graph LR
    OBS["Observations"] --> FE["Feature Extraction"]
    FE --> IF["Isolation Forest<br/>Weight: 0.40"]
    FE --> SVM["One-Class SVM<br/>Weight: 0.35"]
    FE --> AE["Autoencoder<br/>Weight: 0.25"]
    IF --> FUSE["Weighted Fusion"]
    SVM --> FUSE
    AE --> FUSE
    FUSE --> TIER["Tier Assignment<br/>>0.85 FLASH<br/>>0.70 PRIORITY<br/>>threshold ROUTINE"]
```

## Models

### Isolation Forest

- **Purpose:** General-purpose outlier detection across all feature dimensions
- **Algorithm:** Ensemble of random trees that isolate anomalies with fewer splits
- **Features:** Full observation feature vector (source type, geographic coordinates, temporal features, signal summary statistics)
- **Training:** Unsupervised on accumulated sweep data
- **Score normalization:** Raw anomaly score (-1 to 0) mapped to 0-1 via sigmoid
- **Weight:** 0.40 (highest — most robust to feature distribution)

### One-Class SVM (per source type)

- **Purpose:** Source-specific anomaly detection — learns the "normal" distribution for each source type independently
- **Algorithm:** RBF kernel SVM fit on normal observations
- **Features:** Source-specific feature subset (e.g., FRP + brightness for FIRMS, fatalities + geo_precision for ACLED)
- **Training:** One model per source type with sufficient data
- **Score normalization:** Distance from decision boundary mapped to 0-1
- **Weight:** 0.35

### Autoencoder

- **Purpose:** Sweep-level pattern detection — learns the typical observation distribution of a complete sweep cycle
- **Algorithm:** Feed-forward autoencoder (encoder → bottleneck → decoder)
- **Features:** Sweep-level statistics (observation count per source, geographic distribution, temporal density)
- **Anomaly signal:** Reconstruction error — high error indicates the sweep pattern deviates from learned normal
- **Training:** On accumulated sweep-level feature vectors
- **Score normalization:** Reconstruction MSE percentile mapped to 0-1
- **Weight:** 0.25

## Score Fusion

```python
combined = (0.40 * if_score + 0.35 * svm_score + 0.25 * ae_score) / (0.40 + 0.35 + 0.25)
```

Missing model scores are excluded (weights renormalized). If no models are loaded, `combined_score = 0.0`.

## Tier Assignment

| Combined Score | Tier | Action |
|---------------|------|--------|
| > 0.85 | FLASH | Immediate review |
| > 0.70 | PRIORITY | Warrants attention |
| > threshold (default 0.60) | ROUTINE | Pattern analysis |
| <= threshold | — | Not flagged |

## Training Procedure

```bash
# On ThinkStation (GPU available)
python scripts/training/train_anomaly_models.py \
  --data-start 2024-01-01 \
  --data-end 2024-06-30 \
  --export-onnx \
  --version v0.2
```

1. Fetches observations from PostgreSQL for the specified period
2. Extracts features per observation and per sweep
3. Trains isolation forest on full dataset
4. Trains per-source OCSVM on source-specific subsets
5. Trains autoencoder on sweep-level features
6. Exports all models to ONNX format
7. Saves to `models/anomaly/` with version prefix

## Deployment

```bash
# Sync models to NFS
rsync -avz models/ pi@10.0.20.11:/mnt/nexus-nas/orbital-sigint/models/

# Update inference service
kubectl -n orbital-sigint set env deploy/inference MODEL_VERSION=v0.2
kubectl -n orbital-sigint rollout restart deploy/inference
```

The inference service on nexus-ai loads models from NFS at startup. ONNX Runtime provides efficient CPU inference. For Hailo-8L acceleration, models are compiled to HEF format.

## Feature Extraction

Features are extracted by `services/inference/scorer.py`:

- **Observation-level:** Source type (one-hot), lat/lon, hour of day, day of week, confidence_raw, signal_summary statistics
- **Sweep-level:** Observation count per source, geographic centroid, spatial spread, temporal density, source diversity index
- **RF features:** PSD statistics, spectral flatness, occupied bandwidth, SNR (from `services/normalization/rf_features.py`)

## Scoring API

```bash
# Check inference health
curl http://10.0.20.4:8501/health

# Score observations (internal, called by sweep runner)
curl -X POST http://10.0.20.4:8501/score/anomalies \
  -H "Content-Type: application/json" \
  -d '{"observations": [...], "threshold": 0.6}'
```
