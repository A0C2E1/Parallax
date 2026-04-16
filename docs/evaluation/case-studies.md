# Case Studies

Pre-defined case studies for evaluating system performance on specific historical conflict periods.

## Available Studies

| Study | Period | Region | Focus |
|-------|--------|--------|-------|
| `ukraine_2024_q1` | Jan-Mar 2024 | Ukraine | Missile strikes, drone campaigns, energy infrastructure |
| `yemen_2024` | Jan-Jun 2024 | Red Sea / Yemen | Houthi maritime campaign, coalition responses |
| `gaza_2024` | Jan-Jun 2024 | Gaza Strip | Dense urban conflict, high-frequency events |

## Running a Case Study

```bash
# Pre-defined study
python scripts/evaluation/run_case_study.py --study ukraine_2024_q1

# Custom study
python scripts/evaluation/run_case_study.py \
  --custom \
  --start 2024-01-01 \
  --end 2024-03-31 \
  --bbox 22,44,40.5,52.5

# Output: docs/evaluation/case_studies/case_study_<name>.md + _metrics.json
```

## Ukraine Q1 2024

**Context:** Q1 2024 saw sustained Russian missile and drone campaigns targeting Ukrainian energy infrastructure, with significant Shahed drone attacks and ballistic missile strikes on major cities. This period provides dense, well-documented conflict events ideal for testing multi-source correlation.

**Data domains tested:**

- ACLED armed conflict events (primary ground truth)
- GDELT news/media event extraction
- NASA FIRMS thermal detections (explosion/fire signatures)
- OpenSky ADS-B (flight pattern disruptions)
- CelesTrak ISS orbital geometry

**Key questions:**

1. Can the system correlate ACLED conflict events with FIRMS thermal signatures?
2. Does FLASH-tier (multi-domain) achieve higher precision than ROUTINE?
3. What fraction of events were ISS-observable?
4. What is the detection delay from event to system alert?

## Yemen / Red Sea 2024

**Context:** The Houthi maritime campaign and coalition military responses provide a multi-domain test case: conflict events, maritime AIS disruptions, flight pattern changes, and thermal signatures from strikes.

**Data domains tested:**

- ACLED conflict events
- AIS maritime vessel diversions (ships rerouting around Bab el-Mandeb)
- OpenSky flight path changes
- FIRMS thermal detections from coalition strikes
- GDELT media coverage intensity

**Key questions:**

1. Can cross-domain correlation detect maritime events (conflict + AIS + ADS-B)?
2. Does the correlation engine link surface events to air domain observations?
3. What is the source agreement rate for multi-domain events?

## Gaza 2024

**Context:** Dense urban conflict with extremely high-frequency events. Tests the system's ability to handle event density and distinguish between event types in a confined geographic area (~100km x 110km).

**Key questions:**

1. How does the system handle event density (hundreds per day in a small area)?
2. Can HDBSCAN clustering separate distinct events in close proximity?
3. Does spatial proximity alone produce excessive false positives?
4. What is the precision breakdown by event type?

## Report Format

Each case study generates a Markdown report with:

- Data inventory (observation counts, source distribution)
- System performance table (recall, precision, F1, FP rate)
- Alert tier breakdown (per-tier true positives and precision)
- Confidence calibration table
- Key findings (4 analytical sections)
- Methodology and limitations
- Reproducibility command

Reports are saved to `docs/evaluation/case_studies/`.
