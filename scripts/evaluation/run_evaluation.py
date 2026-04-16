#!/usr/bin/env python3
"""Run replay evaluation and generate a report.

Feeds historical observations through the full analytics pipeline (rules
engine + ML + correlation) and compares outputs against known ground-truth
historical reference events.

Usage::

    # Basic evaluation
    python scripts/evaluation/run_evaluation.py \\
        --start 2024-01-01 --end 2024-03-01

    # With geographic filter (Middle East)
    python scripts/evaluation/run_evaluation.py \\
        --start 2024-01-01 --end 2024-12-31 \\
        --bbox 30,25,55,42

    # Custom match thresholds
    python scripts/evaluation/run_evaluation.py \\
        --start 2024-01-01 --end 2024-03-01 \\
        --match-radius 30 --match-time 12

    # Output to custom directory
    python scripts/evaluation/run_evaluation.py \\
        --start 2024-01-01 --end 2024-03-01 \\
        --output-dir docs/evaluation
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

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("evaluation")


# ======================================================================
# Main
# ======================================================================


async def run(args: argparse.Namespace) -> None:
    from services.db.engine import async_session_factory
    from services.replay.evaluator import ReplayEvaluator

    t_start = datetime.fromisoformat(args.start).replace(tzinfo=timezone.utc)
    t_end = datetime.fromisoformat(args.end).replace(tzinfo=timezone.utc)
    bbox = (
        tuple(float(x) for x in args.bbox.split(",")) if args.bbox else None
    )

    evaluator = ReplayEvaluator(
        match_radius_km=args.match_radius,
        match_time_hours=args.match_time,
    )

    async with async_session_factory() as session:
        metrics = await evaluator.evaluate(session, t_start, t_end, bbox)

    # ---- Save results ----
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)

    metrics_path = out / f"{metrics.run_id}_metrics.json"
    with open(metrics_path, "w") as f:
        json.dump(asdict(metrics), f, indent=2, default=str)
    logger.info("Metrics saved: %s", metrics_path)

    report_path = out / f"{metrics.run_id}_report.md"
    with open(report_path, "w") as f:
        f.write(_generate_report(metrics, args))
    logger.info("Report saved: %s", report_path)

    # ---- Console summary ----
    _print_summary(metrics, args)


# ======================================================================
# Report generation
# ======================================================================


def _generate_report(m, args) -> str:
    lines = [
        f"# Evaluation Report: {m.run_id}",
        "",
        f"**Generated:** {m.timestamp}  ",
        f"**Period:** {m.time_range_start} → {m.time_range_end}  ",
        f"**Match radius:** {args.match_radius} km  ",
        f"**Match time:** {args.match_time} h  ",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Reference Events | {m.total_reference_events} |",
        f"| Candidate Events | {m.total_candidate_events} |",
        f"| True Positives | {m.true_positives} |",
        f"| False Positives | {m.false_positives} |",
        f"| False Negatives | {m.false_negatives} |",
        f"| **Detection Rate (Recall)** | **{m.detection_rate:.1%}** |",
        f"| **Precision** | **{m.precision:.1%}** |",
        f"| **F1 Score** | **{m.f1_score:.3f}** |",
        f"| False Positive Rate | {m.false_positive_rate:.1%} |",
        f"| Mean Detection Delay | {m.mean_detection_delay_hours:.1f} h |",
        f"| Median Detection Delay | {m.median_detection_delay_hours:.1f} h |",
        "",
        "## Alert Tier Performance",
        "",
        "| Tier | Total | TP | Precision |",
        "|------|-------|----|-----------|",
    ]

    for tier in ("flash", "priority", "routine"):
        d = m.by_tier.get(tier, {})
        lines.append(
            f"| {tier.upper()} | {d.get('total', 0)} "
            f"| {d.get('true_positives', 0)} "
            f"| {d.get('precision', 0):.1%} |"
        )

    lines += [
        "",
        "## Confidence Calibration",
        "",
        "| Bucket | Predicted | Actual | Count |",
        "|--------|-----------|--------|-------|",
    ]

    for bucket in sorted(m.confidence_calibration):
        cal = m.confidence_calibration[bucket]
        lines.append(
            f"| {bucket} | {cal['predicted_confidence']:.2f} "
            f"| {cal['actual_accuracy']:.2f} "
            f"| {cal['count']} |"
        )

    lines += [
        "",
        "## Methodology",
        "",
        f"- Match radius: {args.match_radius} km",
        f"- Match time window: {args.match_time} h",
        "- Matching: greedy best-quality-first from reference events",
        "- Ground truth: Historical Reference Events (ACLED / SIPRI / Kaggle)",
        "- Pipeline: rules engine + anomaly detection + correlation",
        "",
        "## Notes",
        "",
        "This report measures system performance against known historical events. "
        "The evaluation is only as good as the ground-truth data. Events absent from "
        "the reference dataset are counted as false positives even if real.",
        "",
        "Confidence calibration shows whether the system's scores predict actual "
        "accuracy. Ideal: predicted confidence ≈ actual accuracy across all buckets.",
    ]

    return "\n".join(lines) + "\n"


def _print_summary(m, args) -> None:
    print()
    print("=" * 60)
    print(f"EVALUATION REPORT: {m.run_id}")
    print("=" * 60)
    print(f"Period: {args.start} → {args.end}")
    print(f"Reference events: {m.total_reference_events}")
    print(f"Candidate events: {m.total_candidate_events}")
    print()
    print(f"Detection rate (recall): {m.detection_rate:.1%}")
    print(f"Precision:               {m.precision:.1%}")
    print(f"F1 score:                {m.f1_score:.3f}")
    print(f"False positive rate:     {m.false_positive_rate:.1%}")
    print()
    print(f"Mean detection delay:    {m.mean_detection_delay_hours:.1f}h")
    print(f"Median detection delay:  {m.median_detection_delay_hours:.1f}h")
    print()
    print("By tier:")
    for tier in ("flash", "priority", "routine"):
        d = m.by_tier.get(tier, {})
        print(
            f"  {tier.upper():10s} {d.get('total', 0):4d} events  "
            f"precision={d.get('precision', 0):.1%}"
        )
    print("=" * 60)


# ======================================================================
# CLI
# ======================================================================


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Run replay evaluation and generate report",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument(
        "--start", required=True, help="Start date (YYYY-MM-DD)"
    )
    p.add_argument(
        "--end", required=True, help="End date (YYYY-MM-DD)"
    )
    p.add_argument(
        "--bbox",
        default=None,
        help="Bounding box: min_lon,min_lat,max_lon,max_lat",
    )
    p.add_argument(
        "--match-radius",
        type=float,
        default=50.0,
        help="Spatial match radius in km (default: 50)",
    )
    p.add_argument(
        "--match-time",
        type=float,
        default=24.0,
        help="Temporal match window in hours (default: 24)",
    )
    p.add_argument(
        "--output-dir",
        default="docs/evaluation",
        help="Output directory for report files",
    )
    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    asyncio.run(run(args))


if __name__ == "__main__":
    main()
