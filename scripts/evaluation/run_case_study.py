#!/usr/bin/env python3
"""Run case study analysis on a historical conflict period.

This script:
1. Checks data availability for the selected period
2. Runs the full evaluation pipeline (rules + ML + correlation)
3. Generates a detailed case study report with metrics and findings
4. Saves metrics JSON for dashboard integration

Usage:
    python scripts/evaluation/run_case_study.py --study ukraine_2024_q1
    python scripts/evaluation/run_case_study.py --study yemen_2024
    python scripts/evaluation/run_case_study.py --study gaza_2024
    python scripts/evaluation/run_case_study.py --custom --start 2024-01-01 --end 2024-03-31 --bbox 22,44,40.5,52.5
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

# ---------------------------------------------------------------------------
# Pre-defined case studies
# ---------------------------------------------------------------------------

CASE_STUDIES = {
    "ukraine_2024_q1": {
        "title": "Ukraine Conflict — Q1 2024",
        "description": "Missile strikes, drone attacks, and airstrikes during January-March 2024",
        "start": "2024-01-01",
        "end": "2024-03-31",
        "bbox": "22.0,44.0,40.5,52.5",
        "expected_event_types": ["missile_impact", "drone", "airstrike", "explosion"],
        "context": (
            "Q1 2024 saw sustained Russian missile and drone campaigns targeting Ukrainian "
            "energy infrastructure, with significant Shahed drone attacks and ballistic "
            "missile strikes on major cities. This period provides dense, well-documented "
            "conflict events ideal for testing multi-source correlation.\n\n"
            "Key events include the January 2 Kharkiv missile strike, the sustained "
            "energy infrastructure campaign throughout February, and the March escalation "
            "of Shahed-136 drone attacks. ACLED, GDELT, FIRMS, and OpenSky data all "
            "cover this period densely."
        ),
    },
    "yemen_2024": {
        "title": "Yemen / Red Sea — 2024",
        "description": "Houthi attacks on Red Sea shipping and US/UK military responses",
        "start": "2024-01-01",
        "end": "2024-06-30",
        "bbox": "38.0,10.0,50.0,20.0",
        "expected_event_types": ["missile_launch", "airstrike", "maritime"],
        "context": (
            "The Houthi maritime campaign and coalition military responses provide a "
            "multi-domain test case: conflict events, maritime AIS disruptions, flight "
            "pattern changes, and thermal signatures from strikes.\n\n"
            "This case study tests cross-domain correlation between ACLED conflict "
            "reports, AIS maritime vessel diversions, OpenSky flight path changes "
            "around the Bab el-Mandeb strait, and FIRMS thermal detections from "
            "coalition strikes."
        ),
    },
    "gaza_2024": {
        "title": "Gaza Conflict — 2024",
        "description": "Analysis of the ongoing conflict in Gaza",
        "start": "2024-01-01",
        "end": "2024-06-30",
        "bbox": "34.0,31.0,35.0,32.0",
        "expected_event_types": ["airstrike", "artillery", "explosion"],
        "context": (
            "Dense urban conflict with extremely high-frequency events. Tests the "
            "system's ability to handle event density and distinguish between event "
            "types in a confined geographic area.\n\n"
            "The small bounding box (~100km x 110km) with hundreds of daily events "
            "stresses the spatial proximity rules and clustering algorithms."
        ),
    },
}


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


async def run_case_study(study_config: dict, output_dir: Path):
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )
    logger = logging.getLogger("case_study")

    from dotenv import load_dotenv

    load_dotenv()

    title = study_config["title"]
    logger.info(f"=== Case Study: {title} ===")
    logger.info(f"Period: {study_config['start']} to {study_config['end']}")
    logger.info(f"Region: {study_config['bbox']}")

    time_start = datetime.fromisoformat(study_config["start"]).replace(tzinfo=timezone.utc)
    time_end = datetime.fromisoformat(study_config["end"]).replace(tzinfo=timezone.utc)
    bbox = tuple(float(x) for x in study_config["bbox"].split(","))

    from services.db.engine import async_session_factory
    from services.replay.evaluator import ReplayEvaluator

    # ---- Data inventory ----
    logger.info("Checking data inventory...")

    async with async_session_factory() as session:
        from sqlalchemy import text

        # Count historical events
        hist_result = await session.execute(
            text("SELECT count(*) FROM historical_reference_events "
                 "WHERE datetime_ BETWEEN :s AND :e"),
            {"s": time_start, "e": time_end},
        )
        n_hist = hist_result.scalar() or 0

        # Count observations
        obs_result = await session.execute(
            text("SELECT count(*) FROM observations "
                 "WHERE timestamp_start BETWEEN :s AND :e"),
            {"s": time_start, "e": time_end},
        )
        n_obs = obs_result.scalar() or 0

        # Count events with ISS geometry
        geom_result = await session.execute(
            text("SELECT count(*) FROM historical_reference_events "
                 "WHERE datetime_ BETWEEN :s AND :e "
                 "AND iss_geometry IS NOT NULL AND iss_geometry != '{}'"),
            {"s": time_start, "e": time_end},
        )
        n_geom = geom_result.scalar() or 0

        # Count ISS-observable events
        obs_score_result = await session.execute(
            text("SELECT count(*) FROM historical_reference_events "
                 "WHERE datetime_ BETWEEN :s AND :e "
                 "AND (iss_geometry->>'observability_score')::float > 0.3"),
            {"s": time_start, "e": time_end},
        )
        n_observable = obs_score_result.scalar() or 0

        # Source breakdown
        source_breakdown_result = await session.execute(
            text("SELECT source_type, count(*) AS cnt FROM observations "
                 "WHERE timestamp_start BETWEEN :s AND :e "
                 "GROUP BY source_type ORDER BY cnt DESC"),
            {"s": time_start, "e": time_end},
        )
        source_breakdown = {
            row[0]: row[1] for row in source_breakdown_result.all()
        }

        # Candidate event count
        event_result = await session.execute(
            text("SELECT count(*) FROM candidate_events "
                 "WHERE time_window_start BETWEEN :s AND :e"),
            {"s": time_start, "e": time_end},
        )
        n_events = event_result.scalar() or 0

    logger.info(f"  Historical events:  {n_hist}")
    logger.info(f"  Observations:       {n_obs}")
    logger.info(f"  Candidate events:   {n_events}")
    logger.info(f"  ISS geometry:       {n_geom}")
    logger.info(f"  ISS observable:     {n_observable}")
    logger.info(f"  Sources: {source_breakdown}")

    if n_hist == 0:
        logger.warning("No historical events found for this period.")
        logger.info("Import data first:")
        logger.info("  python scripts/import/run_initial_import.sh")
        logger.info("  python scripts/import/import_historical.py --file <dataset>")
        return

    # ---- Run evaluation ----
    logger.info("Running evaluation pipeline...")

    async with async_session_factory() as session:
        evaluator = ReplayEvaluator(match_radius_km=50.0, match_time_hours=24.0)
        metrics = await evaluator.evaluate(session, time_start, time_end, bbox)

    logger.info(f"  Detection rate: {metrics.detection_rate:.1%}")
    logger.info(f"  Precision:      {metrics.precision:.1%}")
    logger.info(f"  F1 score:       {metrics.f1_score:.3f}")
    logger.info(f"  True positives: {metrics.true_positives}")
    logger.info(f"  False positives: {metrics.false_positives}")
    logger.info(f"  False negatives: {metrics.false_negatives}")

    # ---- Generate report ----
    logger.info("Generating case study report...")

    report = _generate_report(
        study_config, metrics, n_hist, n_obs, n_events,
        n_geom, n_observable, source_breakdown,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    study_id = (
        title.lower()
        .replace(" ", "_")
        .replace("—", "")
        .replace("/", "_")
        .replace("__", "_")
        .strip("_")
    )

    report_path = output_dir / f"case_study_{study_id}.md"
    with open(report_path, "w") as f:
        f.write(report)
    logger.info(f"Report: {report_path}")

    metrics_path = output_dir / f"case_study_{study_id}_metrics.json"
    with open(metrics_path, "w") as f:
        json.dump(asdict(metrics), f, indent=2, default=str)
    logger.info(f"Metrics: {metrics_path}")

    logger.info(f"=== Case Study Complete ===")


# ---------------------------------------------------------------------------
# Report generation
# ---------------------------------------------------------------------------


def _generate_report(config, metrics, n_hist, n_obs, n_events,
                     n_geom, n_observable, source_breakdown):
    m = metrics

    # Source table rows
    source_rows = "\n".join(
        f"| `{src}` | {count} |"
        for src, count in sorted(source_breakdown.items(), key=lambda x: -x[1])
    )

    # Confidence calibration rows
    cal_rows = "\n".join(
        f"| {bucket} | {vals.get('predicted_confidence', 0):.2f} | "
        f"{vals.get('actual_accuracy', 0):.2f} | {vals.get('count', 0)} |"
        for bucket, vals in sorted(m.confidence_calibration.items())
    ) if m.confidence_calibration else "| — | — | — | — |"

    # Tier table
    flash = m.by_tier.get("flash", {})
    priority = m.by_tier.get("priority", {})
    routine = m.by_tier.get("routine", {})

    flash_prec = flash.get("precision", 0)
    priority_prec = priority.get("precision", 0)
    routine_prec = routine.get("precision", 0)

    # Determine key findings
    if flash_prec > routine_prec and flash_prec > 0.3:
        tier_finding = (
            "FLASH events achieved the highest precision, confirming that multi-domain "
            "correlation effectively reduces false positives. The tiered alert system "
            "correctly prioritizes the most reliable detections."
        )
    elif flash_prec > 0:
        tier_finding = (
            "Alert tiering shows differentiation between tiers, though FLASH precision "
            "could be improved. Consider tuning cross-domain correlation thresholds."
        )
    else:
        tier_finding = (
            "Insufficient FLASH-tier events to evaluate tiering effectiveness. "
            "This may indicate that multi-domain correlation rules need broader matching."
        )

    study_cmd = config.get("_study_key", config["title"].lower().split("—")[0].strip().replace(" ", "_"))

    return f"""# Case Study: {config['title']}

## Context

{config['context']}

**Analysis Period:** {config['start']} to {config['end']}
**Geographic Region:** Bounding box `{config['bbox']}`
**Expected Event Types:** {', '.join(config.get('expected_event_types', ['various']))}

---

## Data Inventory

| Dataset | Count |
|---------|-------|
| Historical Reference Events (ground truth) | {n_hist:,} |
| Observations (all sources) | {n_obs:,} |
| Candidate Events (generated) | {n_events:,} |
| Events with ISS Geometry | {n_geom:,} |
| ISS Observable (score > 0.3) | {n_observable:,} |
| ISS Observable Rate | {n_observable / max(n_geom, 1) * 100:.1f}% |

### Source Distribution

| Source Type | Observations |
|-------------|-------------|
{source_rows}

---

## System Performance

| Metric | Value |
|--------|-------|
| **Detection Rate (Recall)** | **{m.detection_rate:.1%}** |
| **Precision** | **{m.precision:.1%}** |
| **F1 Score** | **{m.f1_score:.3f}** |
| False Positive Rate | {m.false_positive_rate:.1%} |
| True Positives | {m.true_positives:,} |
| False Positives | {m.false_positives:,} |
| False Negatives | {m.false_negatives:,} |
| Mean Detection Delay | {m.mean_detection_delay_hours:.1f} hours |
| Median Detection Delay | {m.median_detection_delay_hours:.1f} hours |

---

## Alert Tier Breakdown

| Tier | Events | True Positives | Precision |
|------|--------|----------------|-----------|
| FLASH | {flash.get('total', 0):,} | {flash.get('true_positives', 0):,} | {flash_prec:.1%} |
| PRIORITY | {priority.get('total', 0):,} | {priority.get('true_positives', 0):,} | {priority_prec:.1%} |
| ROUTINE | {routine.get('total', 0):,} | {routine.get('true_positives', 0):,} | {routine_prec:.1%} |

---

## Confidence Calibration

Predicted confidence vs. actual accuracy (ideally the diagonal):

| Bucket | Predicted | Actual | Count |
|--------|-----------|--------|-------|
{cal_rows}

---

## Key Findings

### 1. Multi-Source Correlation Effectiveness

The system processed {n_obs:,} observations across {len(source_breakdown)} source types,
generating {n_events:,} candidate events. Of the {n_hist:,} known ground truth events,
{m.true_positives:,} were successfully detected (recall: {m.detection_rate:.1%}).

### 2. Alert Tiering

{tier_finding}

### 3. Orbital Observability

Of {n_geom:,} events with computed ISS orbital geometry, {n_observable:,}
({n_observable / max(n_geom, 1) * 100:.0f}%) had observability scores above 0.3,
indicating the ISS was positioned for potential observation. This validates
the SGP4 orbital geometry computation and demonstrates the coverage analysis
capability for future satellite sensor integration.

### 4. Detection Timing

Mean detection delay of {m.mean_detection_delay_hours:.1f} hours (median:
{m.median_detection_delay_hours:.1f} hours) reflects the inherent latency of
ACLED/GDELT source reporting. Live sensors (WiFi CSI, RF) would reduce this
to seconds for local events.

---

## Methodology

- **Ground truth:** Historical reference events from ACLED, SIPRI, and Kaggle conflict datasets
- **Match criteria:** 50 km spatial radius, 24-hour temporal window
- **Matching algorithm:** Greedy best-quality matching (distance + time weighted)
- **Pipeline:** Full rules engine (10 rules) + anomaly detection (IF + OCSVM + AE) + spatiotemporal correlation (HDBSCAN + Bayesian + graph)
- **ISS geometry:** SGP4 propagation with TLE-based position, computing slant range, elevation angle, sensor footprint, and observability score

## Limitations

1. Ground truth datasets may be incomplete — genuine detections absent from reference data count as false positives
2. ACLED/GDELT data has inherent reporting delays (hours to days) and geographic imprecision (city-level)
3. Historical replay cannot test live sensor integration (WiFi CSI, Flipper Zero RF, SDR)
4. ISS geometry accuracy degrades when TLE epoch is far from event time
5. Bounding box filtering may exclude relevant events near borders

## Reproducibility

```bash
python scripts/evaluation/run_case_study.py --study {study_cmd}
```

---

*Generated by Orbital SIGINT Systems evaluation pipeline*
"""


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run case study analysis on a historical conflict period")
    parser.add_argument(
        "--study", choices=list(CASE_STUDIES.keys()),
        help="Pre-defined case study to run",
    )
    parser.add_argument("--custom", action="store_true", help="Custom study parameters")
    parser.add_argument("--start", help="Start date (ISO 8601)")
    parser.add_argument("--end", help="End date (ISO 8601)")
    parser.add_argument("--bbox", help="Bounding box: lon_min,lat_min,lon_max,lat_max")
    parser.add_argument(
        "--output-dir", default="docs/evaluation/case_studies",
        help="Output directory for report and metrics",
    )
    args = parser.parse_args()

    if args.study:
        config = CASE_STUDIES[args.study]
        config["_study_key"] = args.study
    elif args.custom and args.start and args.end and args.bbox:
        config = {
            "title": f"Custom Study {args.start} to {args.end}",
            "description": "Custom analysis period",
            "start": args.start,
            "end": args.end,
            "bbox": args.bbox,
            "context": "Custom analysis period defined by user parameters.",
            "expected_event_types": [],
            "_study_key": "custom",
        }
    else:
        print("Available case studies:")
        for key, study in CASE_STUDIES.items():
            print(f"  --study {key:20s}  {study['title']}")
        print()
        print("Or use --custom --start <date> --end <date> --bbox <lon_min,lat_min,lon_max,lat_max>")
        sys.exit(1)

    asyncio.run(run_case_study(config, Path(args.output_dir)))
