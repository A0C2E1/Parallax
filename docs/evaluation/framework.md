# Evaluation Framework

Measures system performance by replaying historical conflict data through the full analytics pipeline and comparing generated candidate events against known ground truth.

## Methodology

```mermaid
graph LR
    GT["Ground Truth<br/>(Historical Events)"] --> MATCH["Greedy Matching<br/>50km / 24h"]
    CE["Candidate Events<br/>(System Output)"] --> MATCH
    MATCH --> TP["True Positives"]
    MATCH --> FP["False Positives"]
    MATCH --> FN["False Negatives"]
    TP & FP & FN --> MET["Metrics<br/>Recall, Precision, F1"]
```

1. **Select time range** and optional geographic bounding box
2. **Load ground truth** — historical reference events from PostgreSQL
3. **Load system output** — candidate events generated during that period
4. **Match** — greedy best-quality matching between candidate and reference events
5. **Compute metrics** — detection rate, precision, F1, confidence calibration, per-tier breakdown

## Matching Algorithm

For each reference event, find the best matching candidate event within:

- **Spatial threshold:** 50 km (configurable via `--match-radius`)
- **Temporal threshold:** 24 hours (configurable via `--match-time`)

Match quality score:

```
quality = (1 - distance_km / max_radius) * 0.6 + (1 - time_delta_hours / max_time) * 0.4
```

Matching is greedy: the best-quality match is assigned first, then removed from the candidate pool. This prevents double-counting.

## Metrics

### Primary Metrics

| Metric | Formula | Interpretation |
|--------|---------|---------------|
| **Detection Rate (Recall)** | TP / (TP + FN) | What fraction of real events did we find? |
| **Precision** | TP / (TP + FP) | What fraction of our alerts were real? |
| **F1 Score** | 2 * (P * R) / (P + R) | Harmonic mean of precision and recall |
| **False Positive Rate** | FP / (FP + TP) | Fraction of alerts that were false |

### Detection Delay

- **Mean detection delay:** Average hours between reference event time and matched candidate event time
- **Median detection delay:** More robust to outliers than mean

### Per-Tier Breakdown

Each alert tier (FLASH, PRIORITY, ROUTINE) is evaluated independently:

| Tier | Expected Behavior |
|------|------------------|
| FLASH | Highest precision (multi-domain correlation reduces false positives) |
| PRIORITY | Moderate precision (strong single-domain evidence) |
| ROUTINE | Lower precision (more permissive, catches more events at cost of FP) |

### Confidence Calibration

Groups events into confidence buckets (e.g., 0.0-0.2, 0.2-0.4, ...) and compares:
- **Predicted confidence:** Mean system confidence in the bucket
- **Actual accuracy:** Fraction of events in the bucket that matched ground truth

Ideal: the diagonal (80% confidence → 80% accuracy).

## Running Evaluations

### Basic Evaluation

```bash
python scripts/evaluation/run_evaluation.py \
  --start 2024-01-01 --end 2024-06-30
```

### With Geographic Filter

```bash
python scripts/evaluation/run_evaluation.py \
  --start 2024-01-01 --end 2024-03-31 \
  --bbox 22,44,40.5,52.5  # Ukraine
```

### Case Study

```bash
python scripts/evaluation/run_case_study.py --study ukraine_2024_q1
```

### Via API

```bash
curl -X POST http://localhost:8768/api/v1/evaluation/run \
  -H "Content-Type: application/json" \
  -d '{"start": "2024-01-01", "end": "2024-03-31", "match_radius": 50.0}'
```

## Performance Tracking

Track metrics across model versions and evaluation runs:

```bash
# View metric trend
curl http://localhost:8768/api/v1/evaluation/performance/trend?metric=f1_score&last_n=10

# Compare two model versions
curl "http://localhost:8768/api/v1/evaluation/performance/compare?a=v0.1&b=v0.2"
```

## Ground Truth Sources

| Dataset | Format | Coverage |
|---------|--------|----------|
| ACLED | CSV (acled_csv) | Global armed conflict, 1997-present |
| Kaggle Ukraine Missiles | CSV (kaggle_missile) | Ukraine missile strikes 2022-2024 |
| SIPRI | CSV (sipri) | Arms trade and military expenditure |
| Generic CSV | CSV (generic_csv) | Any dataset with lat, lon, datetime, event_class |

Import via CLI or API:

```bash
python scripts/import/import_historical.py \
  --file data/reference/acled_ukraine.csv \
  --format acled_csv \
  --provenance acled_ukraine_2024
```
