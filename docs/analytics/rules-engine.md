# Rules Engine

10 deterministic rules evaluated on every sweep cycle. Rules fire before any ML processing, providing a reliable analytical baseline.

## Architecture

```mermaid
graph LR
    OBS["Observations"] --> CTX["Rule Context"]
    CTX --> R1["Rule 1..10"]
    R1 --> M["Rule Matches"]
    M --> T["Tier Assignment"]
    T --> CE["Candidate Events"]
```

- **Engine:** `services/rules_engine/engine.py`
- **Pipeline:** `services/rules_engine/pipeline.py`
- **Individual rules:** `services/rules_engine/rules/`

## Rule List

### 1. Conflict-Thermal Correlation

| Field | Value |
|-------|-------|
| **ID** | `conflict_thermal_proximity` |
| **Severity** | FLASH |
| **Priority** | 1 |
| **Description** | Armed conflict event (ACLED) within spatial and temporal proximity of a satellite thermal detection (FIRMS) |
| **Parameters** | `radius_km`: 30, `time_hours`: 6, `frp_threshold_mw`: 500 |
| **Explanation format** | "Conflict-thermal correlation: ACLED event within {dist}km and {hours}h of FIRMS detection (FRP: {frp} MW)" |

**Trigger scenario:** An ACLED "Explosions/Remote violence" event in Kharkiv correlates with a FIRMS thermal hotspot (FRP 850 MW) detected 28 km away, 4 hours later.

### 2. FRP Flash Threshold

| Field | Value |
|-------|-------|
| **ID** | `frp_flash_threshold` |
| **Severity** | PRIORITY |
| **Priority** | 2 |
| **Description** | Extremely high fire radiative power indicating a major explosion or industrial fire |
| **Parameters** | `frp_threshold_mw`: 1000 |
| **Explanation format** | "FRP flash: {frp} MW exceeds threshold ({threshold} MW)" |

### 3. Mass Casualty Threshold

| Field | Value |
|-------|-------|
| **ID** | `mass_casualty_threshold` |
| **Severity** | FLASH |
| **Priority** | 3 |
| **Description** | Conflict event with fatalities exceeding threshold |
| **Parameters** | `fatality_threshold`: 10 |
| **Explanation format** | "Mass casualty event: {fatalities} fatalities reported" |

### 4. Source Agreement

| Field | Value |
|-------|-------|
| **ID** | `source_agreement` |
| **Severity** | FLASH |
| **Priority** | 4 |
| **Description** | Three or more independent source types report observations in the same area and time window |
| **Parameters** | `min_sources`: 3, `radius_km`: 50 |
| **Explanation format** | "Source agreement: {count} sources ({types}) within {radius}km" |

### 5. Triple-Domain Proximity

| Field | Value |
|-------|-------|
| **ID** | `triple_domain_proximity` |
| **Severity** | FLASH |
| **Priority** | 5 |
| **Description** | Three different data domains converge spatially |
| **Parameters** | `radius_km`: 75 |

### 6. Timing Overlap

| Field | Value |
|-------|-------|
| **ID** | `timing_overlap` |
| **Severity** | PRIORITY |
| **Priority** | 6 |
| **Description** | Multiple sources report within a narrow temporal window at the same location |
| **Parameters** | `window_seconds`: 300, `radius_km`: 50 |

### 7. Rate Spike

| Field | Value |
|-------|-------|
| **ID** | `rate_spike` |
| **Severity** | PRIORITY |
| **Priority** | 7 |
| **Description** | Observation rate for a source type exceeds baseline by a multiplier |
| **Parameters** | `multiplier`: 3.0 |

### 8. ISS Overpass Correlation

| Field | Value |
|-------|-------|
| **ID** | `iss_overpass_correlation` |
| **Severity** | ROUTINE |
| **Priority** | 8 |
| **Description** | Event occurs during an ISS pass with observability score above threshold |

### 9. GPS Jamming Zone

| Field | Value |
|-------|-------|
| **ID** | `gps_jamming_zone` |
| **Severity** | PRIORITY |
| **Priority** | 9 |
| **Description** | Multiple aircraft report navigation anomalies in the same region |

### 10. CSI Anomaly Escalation

| Field | Value |
|-------|-------|
| **ID** | `csi_anomaly_escalation` |
| **Severity** | ROUTINE |
| **Priority** | 10 |
| **Description** | WiFi CSI motion anomaly or environment change detected |

## Operator Controls

Rules can be toggled at runtime via the API or dashboard:

```bash
# Toggle a rule
curl -X POST http://localhost:8768/api/v1/rules/conflict_thermal_proximity/toggle

# List all rules with current state
curl http://localhost:8768/api/v1/rules/
```

Changes take effect on the next sweep cycle without restart.
