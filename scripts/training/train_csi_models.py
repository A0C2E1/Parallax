#!/usr/bin/env python3
"""End-to-end WiFi CSI model training pipeline.

Run on the ThinkStation after collecting labeled data with
``collect_csi_data.py``.

Workflow::

    # 1. Collect sessions (on a machine with live CSI data)
    python scripts/training/collect_csi_data.py --session empty --duration 300
    python scripts/training/collect_csi_data.py --session present_moving --duration 120

    # 2. Merge into one dataset
    python scripts/training/collect_csi_data.py --merge

    # 3. Train all three tiers
    python scripts/training/train_csi_models.py

    # Or train a single tier
    python scripts/training/train_csi_models.py --tier 1  # presence
    python scripts/training/train_csi_models.py --tier 2  # motion anomaly
    python scripts/training/train_csi_models.py --tier 3  # fingerprint
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

logger = logging.getLogger("train_csi")


def run(args: argparse.Namespace) -> None:
    from services.inference.training.csi_fingerprint import (
        EnvironmentFingerprintTrainer,
    )
    from services.inference.training.csi_motion import MotionAnomalyTrainer
    from services.inference.training.csi_presence import PresenceModelTrainer
    from services.normalization.csi_features import CSIFeatureExtractor

    data_dir = Path(args.data_dir)
    feat_path = data_dir / "features.npy"

    if not feat_path.exists():
        logger.error("No training data at %s. Run collect_csi_data.py first.", data_dir)
        return

    features = np.load(feat_path)
    with open(data_dir / "labels.json") as f:
        labels: list[dict] = json.load(f)

    presence_file = data_dir / "presence_labels.npy"
    motion_file = data_dir / "motion_labels.npy"

    presence_labels = (
        np.load(presence_file)
        if presence_file.exists()
        else np.array([l["presence"] for l in labels])
    )
    motion_labels = (
        np.load(motion_file)
        if motion_file.exists()
        else np.array([l["motion"] for l in labels])
    )

    ext = CSIFeatureExtractor()

    logger.info("Training data: %s, %d labels", features.shape, len(labels))
    logger.info(
        "Presence: %d positive, %d negative",
        int(presence_labels.sum()),
        int((1 - presence_labels).sum()),
    )
    logger.info(
        "Motion:   %d positive, %d negative",
        int(motion_labels.sum()),
        int((1 - motion_labels).sum()),
    )

    # ==================================================================
    # Tier 1: Presence Detection
    # ==================================================================
    if args.tier is None or args.tier == 1:
        logger.info("=== Tier 1: Presence Detection ===")
        trainer = PresenceModelTrainer(models_dir=args.models_dir)

        trainer.train_svm(features, presence_labels, version=args.version)

        if features.shape[0] >= 200:
            trainer.train_cnn(
                features,
                presence_labels,
                epochs=args.epochs,
                version=args.version,
            )
        else:
            logger.warning(
                "Skipping CNN: need ≥200 samples, have %d", features.shape[0]
            )

    # ==================================================================
    # Tier 2: Motion Anomaly
    # ==================================================================
    if args.tier is None or args.tier == 2:
        logger.info("=== Tier 2: Motion Anomaly ===")

        normal_mask = presence_labels == 0
        normal_feat = features[normal_mask]

        if normal_feat.shape[0] >= 50:
            # Use only temporal + correlation features
            t_start = ext.FRAME_FEATURES
            t_end = t_start + ext.TEMPORAL_FEATURES + ext.CORRELATION_FEATURES
            motion_feat = normal_feat[:, t_start:t_end]

            trainer = MotionAnomalyTrainer(models_dir=args.models_dir)
            trainer.train(
                motion_feat,
                epochs=args.epochs,
                version=args.version,
            )
        else:
            logger.warning(
                "Not enough normal samples for motion model: %d (need 50+)",
                normal_feat.shape[0],
            )

    # ==================================================================
    # Tier 3: Environment Fingerprinting
    # ==================================================================
    if args.tier is None or args.tier == 3:
        logger.info("=== Tier 3: Environment Fingerprinting ===")

        empty_mask = np.array(
            [l.get("label") == "empty" for l in labels], dtype=bool
        )
        empty_feat = features[empty_mask]
        empty_labels = [l for l, m in zip(labels, empty_mask) if m]

        if empty_feat.shape[0] >= 30:
            fp_dim = ext.FINGERPRINT_FEATURES

            by_node: dict[str, list[np.ndarray]] = {}
            for feat, lbl in zip(empty_feat, empty_labels):
                nid = lbl.get("node_id", "unknown")
                by_node.setdefault(nid, []).append(feat[-fp_dim:])

            by_node_np = {k: np.stack(v) for k, v in by_node.items()}

            trainer = EnvironmentFingerprintTrainer(models_dir=args.models_dir)
            trainer.train_per_node(by_node_np, version=args.version)
        else:
            logger.warning(
                "Not enough empty-room samples for fingerprinting: %d (need 30+)",
                empty_feat.shape[0],
            )

    # ==================================================================
    # Summary
    # ==================================================================
    logger.info("=== CSI model training complete ===")
    models_path = Path(args.models_dir)
    if models_path.exists():
        for f in sorted(models_path.glob("csi_*")):
            if f.is_file():
                logger.info("  %-50s %.1f KB", f.name, f.stat().st_size / 1024)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Train WiFi CSI intelligence models (Tiers 1–3)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument(
        "--data-dir",
        default="data/csi_training/merged",
        help="Path to merged training dataset",
    )
    p.add_argument(
        "--models-dir",
        default="models/csi",
        help="Output directory for trained models",
    )
    p.add_argument(
        "--tier",
        type=int,
        choices=[1, 2, 3],
        default=None,
        help="Train a specific tier only (default: all)",
    )
    p.add_argument(
        "--version",
        default="v0.1",
        help="Model version string",
    )
    p.add_argument(
        "--epochs",
        type=int,
        default=50,
        help="Training epochs for CNN / autoencoder (default: 50)",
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

    run(args)


if __name__ == "__main__":
    main()
