# Orbital SIGINT Systems — Demo Video Script

**Target length:** 8-12 minutes
**Audience:** Technical evaluators, hiring managers, conference reviewers
**Tone:** Professional, direct, no hype. Let the system speak for itself.

---

## Scene 1: Opening (0:00 - 0:30)

**Visual:** Dark screen fading into the dashboard map, zoomed out showing global view with data points loading.

**Narration:**
"This is Orbital SIGINT Systems — a distributed multi-source anomaly detection and event correlation platform. It fuses data from local RF sensors, satellite thermal detection, conflict databases, flight tracking, maritime monitoring, and ISS orbital telemetry into scored, explainable intelligence. Everything runs on a Raspberry Pi cluster with AI accelerators."

**Action:** Zoom from global view into the Middle East region showing dense conflict data.

---

## Scene 2: Data Sources (0:30 - 2:00)

**Visual:** Toggle data layers on one by one in the sidebar Layer Panel.

**Narration:**
"The system ingests from 15 source types across independent domains."

**Action sequence:**

1. Enable "Conflict Events" layer → red markers appear (ACLED + GDELT)
   "Armed conflict events from ACLED and global event data from GDELT."

2. Enable "Thermal / FIRMS" layer → orange heatmap appears
   "NASA FIRMS satellite thermal detections — fires, explosions, industrial activity."

3. Enable "ISS / Orbital" layer → cyan ground track with position marker appears
   "ISS orbital telemetry with computed viewing geometry. The track shows where the station has been and where it's going."

4. Enable "Flights / ADS-B" layer → aircraft markers appear
   "Real-time flight tracking from OpenSky's ADS-B network."

5. Enable "Maritime" layer → ship markers appear
   "AIS maritime vessel positions from AISStream."

6. Enable "Radiation" layer → yellow dots appear
   "Environmental radiation monitoring from Safecast's volunteer network."

**Narration:**
"Each source has its own standalone module following the Crucix pattern — a design where every data source is a self-contained unit with its own error handling. Sources are queried in parallel every 15 minutes. If one source fails, the others continue unaffected. All data normalizes into the same Observation schema with a common confidence score."

**Visual:** Briefly show the architecture diagram overlay (Cpu button in top bar).

---

## Scene 3: Alert System (2:00 - 3:30)

**Visual:** Focus on the Alert Feed in the left sidebar. Multiple colored alert cards visible.

**Narration:**
"The system generates three tiers of alerts based on confidence and source diversity."

**Action:** Click on a FLASH alert (red border).

"FLASH alerts indicate multi-domain correlation with high confidence — in this case, a conflict event from ACLED corroborated by a satellite thermal detection from FIRMS within 30 kilometers and 6 hours. Two independent sensors, two independent domains, one conclusion."

**Visual:** Evidence panel slides in from the right showing:
- Map zoomed to event location with both observation markers
- Contributing sources listed (ACLED conflict event + FIRMS thermal hotspot)
- Confidence score ring (filled to ~85%)
- Explanation text: "Conflict-thermal correlation: ACLED event within 28km and 4.2h of FIRMS detection (FRP: 850 MW)"
- ISS geometry section (if available)

**Narration:**
"Every alert includes a full evidence chain: which sources contributed, what rule or model triggered it, the spatial and temporal proximity between observations, and a confidence score with uncertainty bounds. Nothing is a black box."

**Action:** Click on a PRIORITY alert (yellow), then a ROUTINE alert (blue) to show the tier hierarchy.

"PRIORITY alerts have strong single-domain evidence or moderate cross-domain support. ROUTINE alerts are lower confidence — pattern analysis candidates rather than actionable intelligence."

---

## Scene 4: Rules Engine (3:30 - 4:30)

**Visual:** Open the rules status section (accessible from sidebar or evaluation panel).

**Narration:**
"Ten deterministic rules run on every sweep cycle. These are the analytical baseline — they produce alerts before any machine learning runs."

**Action:** Show the rule list with toggle switches:

"Some examples:"

- "Conflict-Thermal Correlation — the signature pattern for airstrikes. When an armed conflict event appears within 30 kilometers and 6 hours of a satellite thermal detection with fire radiative power above 500 megawatts, that's a high-confidence match."

- "Source Agreement — fires when three or more independent source types report observations in the same area within the same time window. Three independent datasets agreeing is statistically significant."

- "GPS Jamming Zone Alert — derived from ADS-B data. When multiple aircraft in a region report navigation anomalies, the system flags a probable GPS jamming zone."

**Visual:** Toggle a rule off, then back on, to show operator control.

"Operators can disable noisy rules in real-time without restarting any service. The change takes effect on the next sweep."

---

## Scene 5: ISS Orbital Geometry (4:30 - 5:30)

**Visual:** Click on a historical event marker that has ISS geometry data. The Evidence panel opens.

**Narration:**
"For historical events, the system computes full ISS viewing geometry using SGP4 orbital propagation with TLE data from CelesTrak."

**Visual:** Evidence panel showing the geometry section with all fields:
- ISS position (lat, lon, altitude)
- Slant range to event (km)
- Elevation angle (degrees)
- Time in view (seconds)
- Solar elevation (degrees)
- Sensor footprint area (km²)
- Observability score (0-1)

"This answers the question: could a sensor on the ISS have observed this event? The observability score is a composite of elevation angle, slant range, time in view, and solar illumination conditions."

**Action:** Enable the historical layer. Pan the map showing events color-coded by observability score:
- Red markers: low observability (ISS far away or bad angle)
- Yellow markers: moderate observability
- Green markers: high observability (ISS overhead with good geometry)

"Historical events color-coded by orbital observability. Green events were geometrically observable during an ISS pass. This analysis covers thousands of reference events across multiple conflict zones."

---

## Scene 6: Timeline and Replay (5:30 - 6:30)

**Visual:** Expand the timeline panel at the bottom of the dashboard.

**Narration:**
"The timeline shows observation density across all source types over time. Each bar represents a time window, with height proportional to observation count."

**Action:** Select a 7-day date range. Click Play on the replay controls.

"Historical replay scrubs through past data as if it were live. Watch the ISS ground track advance across the map and events appear at their recorded timestamps."

**Visual:** Replay running at 10x speed. The ISS track marker moves along its ground track. Conflict events, thermal detections, and flight data pop up as the timeline cursor reaches their timestamps. Alerts appear in the feed.

"This is how we evaluate the system — replay periods with known events and measure how many the pipeline detects, at what confidence, and with what delay."

**Action:** Pause replay. Show the speed controls (1x, 2x, 5x, 10x).

---

## Scene 7: ML Anomaly Detection (6:30 - 7:30)

**Visual:** Show an ML-generated candidate event in the alert feed (event type starts with "ml_anomaly_").

**Narration:**
"Beyond deterministic rules, the system runs three types of anomaly detection models in ensemble."

**Action:** Open the evidence panel for an ML anomaly event.

"Isolation forest catches observations that are statistically unusual across all features. Per-source one-class SVMs learn the normal distribution of each data source and flag deviations. An autoencoder learns the typical pattern of a sweep cycle and flags reconstruction errors."

"The three model scores are combined with weighted fusion — isolation forest at 40%, SVM at 35%, autoencoder at 25%. Combined scores above 0.85 become FLASH alerts, above 0.7 become PRIORITY."

**Visual:** Show the model status panel (BarChart3 button in top bar).

"Models are trained on the ThinkStation's GPU, exported to ONNX format, and deployed to a Hailo-8L neural accelerator on the inference node — 26 TOPS of edge inference on a $70 M.2 module."

---

## Scene 8: The Hardware (7:30 - 8:30)

**Visual:** Open the Node Health panel (Server button in top bar) showing the cluster status.

**Narration:**
"The entire system runs on five Raspberry Pi 5 nodes connected by a PoE switch."

**Action:** Walk through each node card showing health status:

- "nexus-master: K3s server, PostgreSQL with PostGIS, Redis, and the Rust ingestion service handling UDP sensor data."
- "nexus-ai: Hailo-8L accelerator running the anomaly detection inference service."
- "nexus-admin: The FastAPI backend serving this dashboard, the sweep runner querying all data sources, and the internet gateway."
- "nexus-storage: 1.8 terabytes of NVMe storage serving as the NFS archive for IQ recordings, model artifacts, and replay data."

**Visual:** Optional picture-in-picture showing the physical Pi cluster on the shelf.

"Plus four ESP32-S3 nodes collecting WiFi channel state information for indoor presence detection, and a Flipper Zero for 433 MHz RF monitoring. The entire WireGuard mesh VPN encrypts all inter-node traffic."

"Total hardware cost: under $2,000. Deploying K3s, the Helm chart, and all services takes one script."

---

## Scene 9: Evaluation Results (8:30 - 9:30)

**Visual:** Open the evaluation dashboard (BarChart3 button).

**Narration:**
"The system is measured against historical ground truth data. We import known conflict events — verified missile strikes, airstrikes, drone attacks — and replay observations from that period through the full pipeline."

**Visual:** Show the four headline metric cards:
- Detection Rate (Recall)
- Precision
- F1 Score
- False Positive Rate

"Detection rate measures how many known events the system found. Precision measures how many of its alerts were real. F1 is the harmonic mean."

**Visual:** Show confidence calibration chart.

"Confidence calibration shows whether the system's self-reported confidence matches reality. When it says 80% confident, is it right 80% of the time?"

**Action:** Show the alert tier breakdown.

"FLASH alerts — the highest tier — achieve the best precision, confirming that multi-domain correlation effectively filters noise. This is the core insight: independent data sources agreeing is a strong signal."

---

## Scene 10: Closing (9:30 - 10:00)

**Visual:** Zoom back out to global view. All data layers active. Dashboard fully populated with observations, events, ISS track, and alerts.

**Narration:**
"Orbital SIGINT Systems. Distributed multi-source anomaly detection. Deterministic rules plus machine learning ensemble. Edge inference on commodity hardware. Measured against ground truth, documented end to end, and fully explainable."

**Visual:** Brief flash of the Architecture overlay showing all 6 layers.

"Fifteen data sources. Ten correlation rules. Three ML models. Five compute nodes. One integrated platform."

**Fade to black.**

---

## Production Notes

### Pre-Recording Data Preparation

Before recording, ensure the system has sufficient data for a compelling demo:

```bash
# 1. Import historical conflict data
python scripts/import/run_initial_import.sh

# 2. Compute ISS geometry for all historical events
python scripts/import/compute_iss_geometry.py --fetch-tle

# 3. Run at least 10 sweep cycles to populate recent observations
# (leave the system running for ~2.5 hours, or trigger manually)
for i in $(seq 1 10); do
  curl -X POST http://localhost:8768/api/v1/sweeps/trigger
  sleep 60
done

# 4. Train and deploy anomaly detection models
python scripts/training/train_anomaly_models.py --export-onnx

# 5. Run evaluation to have metrics available
python scripts/evaluation/run_evaluation.py --start 2024-01-01 --end 2024-06-30

# 6. Run a case study for the evidence panel
python scripts/evaluation/run_case_study.py --study ukraine_2024_q1

# 7. Verify everything
bash scripts/setup/smoke-test.sh
```

### Screen Recording Setup

- **Resolution:** 1920x1080 (or 2560x1440 scaled to 1080p for sharper text)
- **Browser:** Chrome or Firefox, full-screen dashboard at `http://10.0.20.5:30080`
- **Recording:** OBS Studio, Display Capture, 30fps, CRF 18
- **Environment:** Dark room to match the dashboard aesthetic
- **Mouse:** Use slow, deliberate movements. Pause briefly on each element.
- **Optional:** Picture-in-picture webcam of the physical Pi cluster (bottom-right corner, small)

### Narration Recording

- **Microphone:** USB condenser, pop filter, quiet room
- **Style:** Calm, measured, slightly slower than conversational pace
- **Avoid:** Marketing language ("revolutionary", "game-changing"). Let the metrics and architecture do the talking.
- **Emphasis:** Numbers and specific capabilities. "15 source types", "10 rules", "50-kilometer radius", "26 TOPS".

### Post-Production

- **Titles:** Add text overlays for scene numbers at each transition
- **Music:** Subtle ambient electronic (low volume, fade in/out). Consider tracks from:
  - Tycho — ambient electronic
  - Carbon Based Lifeforms — atmospheric
  - Or use royalty-free from Artlist/Epidemic Sound
- **Transitions:** Cross-dissolve between scenes (0.5s). No flashy transitions.
- **Zoom:** Use smooth zoom animations when transitioning between map regions
- **Code:** If showing any code/terminal, use a large font (16pt+) and pause for readability
- **Export:** H.264, 1080p, ~20 Mbps bitrate, AAC audio 192kbps

### Timing Guide

| Scene | Duration | Cumulative |
|-------|----------|------------|
| 1. Opening | 30s | 0:30 |
| 2. Data Sources | 90s | 2:00 |
| 3. Alert System | 90s | 3:30 |
| 4. Rules Engine | 60s | 4:30 |
| 5. ISS Geometry | 60s | 5:30 |
| 6. Timeline Replay | 60s | 6:30 |
| 7. ML Anomaly Detection | 60s | 7:30 |
| 8. Hardware | 60s | 8:30 |
| 9. Evaluation Results | 60s | 9:30 |
| 10. Closing | 30s | 10:00 |

**Total: ~10 minutes** (within 8-12 minute target)
