#!/usr/bin/env python3
"""End-to-end anomaly model training pipeline.

Run this on the ThinkStation P3 Ultra (10.0.30.3) which has the RTX A1000
GPU for autoencoder training.

Usage examples::

    # Train all model types (IF + OCSVM + autoencoder)
    python scripts/training/train_anomaly_models.py

    # Train only the isolation forest with ONNX export
    python scripts/training/train_anomaly_models.py \\
        --model-type isolation_forest --export-onnx

    # Train per-source SVMs for FIRMS data only
    python scripts/training/train_anomaly_models.py \\
        --source-type api_firms --model-type ocsvm

    # Full pipeline with Hailo compilation
    python scripts/training/train_anomaly_models.py \\
        --export-onnx --compile-hailo

    # Custom hyperparameters
    python scripts/training/train_anomaly_models.py \\
        --contamination 0.03 --n-estimators 300 \\
        --latent-dim 24 --epochs 200
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

import numpy as np

# Ensure project root is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("train_anomaly")


# ======================================================================
# Data fetching
# ======================================================================


async def fetch_training_data(session, source_type: str | None, limit: int):
    """Pull observations from PostgreSQL for training."""
    from services.db.repository import get_observations

    rows = await get_observations(
        session, source_type=source_type, limit=limit
    )
    tag = f" ({source_type})" if source_type else ""
    logger.info("Fetched %d observations%s", len(rows), tag)
    return rows


def orm_to_schemas(orm_rows):
    """Convert ORM Observation objects to Pydantic ObservationRead schemas."""
    from services.shared.schemas import ObservationRead

    schemas = []
    for obj in orm_rows:
        try:
            schemas.append(
                ObservationRead(
                    observation_id=obj.observation_id,
                    source_type=obj.source_type,
                    source_name=obj.source_name,
                    timestamp_start=obj.timestamp_start,
                    timestamp_end=obj.timestamp_end,
                    lat=obj.lat,
                    lon=obj.lon,
                    altitude_m=obj.altitude_m,
                    raw_payload_ref=obj.raw_payload_ref,
                    signal_summary=obj.signal_summary,
                    confidence_raw=obj.confidence_raw,
                    metadata=obj.metadata_,
                    sweep_id=obj.sweep_id,
                    ingested_at=obj.ingested_at,
                )
            )
        except Exception:
            pass
    return schemas


# ======================================================================
# Main pipeline
# ======================================================================


async def run(args: argparse.Namespace) -> None:
    from services.db.engine import async_session_factory
    from services.inference.training.anomaly_models import AnomalyModelTrainer
    from services.inference.training.autoencoder import AutoencoderTrainer
    from services.inference.training.onnx_export import ONNXExporter
    from services.normalization.feature_extraction import FeatureExtractor

    logger.info("=== Anomaly Model Training Pipeline ===")
    logger.info("Models directory: %s", args.models_dir)

    extractor = FeatureExtractor()
    trainer = AnomalyModelTrainer(models_dir=args.models_dir)
    ae_trainer = AutoencoderTrainer(models_dir=args.models_dir)
    exporter = ONNXExporter(models_dir=args.models_dir)

    async with async_session_factory() as session:
        # ---- 1. Fetch data ----
        logger.info("[1/6] Fetching training data …")
        orm_rows = await fetch_training_data(
            session, source_type=args.source_type, limit=args.limit
        )

        if len(orm_rows) < 100:
            logger.error(
                "Insufficient data: %d observations (need ≥100)", len(orm_rows)
            )
            return

        obs_schemas = orm_to_schemas(orm_rows)
        logger.info("Converted %d observations to schemas", len(obs_schemas))

        # ---- 2. Extract & normalise features ----
        logger.info("[2/6] Extracting features …")
        features = extractor.extract_batch(obs_schemas)
        logger.info("Feature matrix: %s", features.shape)

        extractor.fit_normalization(features)
        norm_path = Path(args.models_dir) / "normalization_params.npz"
        extractor.save_normalization(str(norm_path))
        logger.info("Normalisation params saved: %s", norm_path)

        normalised = extractor.normalize(features)

        # ---- 3. Global Isolation Forest ----
        if args.model_type in ("all", "isolation_forest"):
            logger.info("[3/6] Training global Isolation Forest …")
            if_model, if_meta = trainer.train_isolation_forest(
                features=normalised,
                feature_names=extractor.get_feature_names(),
                contamination=args.contamination,
                n_estimators=args.n_estimators,
                version=args.version,
            )
            logger.info(
                "  Anomaly rate: %.2f%%",
                if_meta.training_metrics["anomaly_rate"] * 100,
            )

            if args.export_onnx:
                exporter.export_isolation_forest(
                    if_meta.model_id, test_input=normalised[:10]
                )

        # ---- 4. Per-source One-Class SVMs ----
        if args.model_type in ("all", "ocsvm"):
            logger.info("[4/6] Training per-source One-Class SVMs …")

            features_by_source: dict[str, list] = {}
            for obs, feat in zip(obs_schemas, normalised):
                st = (
                    obs.source_type
                    if isinstance(obs.source_type, str)
                    else obs.source_type.value
                )
                features_by_source.setdefault(st, []).append(feat)

            features_by_source_np = {
                k: np.stack(v) for k, v in features_by_source.items()
            }

            svm_results = trainer.train_per_source_svm(
                features_by_source=features_by_source_np,
                feature_names=extractor.get_feature_names(),
                nu=args.nu,
                version=args.version,
            )

            if args.export_onnx:
                for src, (_, meta) in svm_results.items():
                    exporter.export_ocsvm(
                        meta.model_id,
                        test_input=features_by_source_np[src][:10],
                    )

        # ---- 5. Autoencoder ----
        if args.model_type in ("all", "autoencoder"):
            logger.info("[5/6] Training autoencoder …")
            ae_model, ae_info = ae_trainer.train(
                features=normalised,
                latent_dim=args.latent_dim,
                epochs=args.epochs,
                batch_size=args.batch_size,
                version=args.version,
            )
            logger.info("  Best val loss: %.6f", ae_info["best_val_loss"])
            logger.info("  Threshold p95: %.6f", ae_info["threshold_p95"])

            if args.export_onnx:
                ae_trainer.export_onnx(ae_model, version=args.version)

        # ---- 6. Hailo compilation ----
        if args.compile_hailo:
            logger.info("[6/6] Attempting Hailo compilation …")
            for onnx_path in sorted(Path(args.models_dir).glob("*.onnx")):
                exporter.compile_for_hailo(onnx_path)

    # ---- Summary ----
    logger.info("=== Training Complete ===")
    models_path = Path(args.models_dir)
    if models_path.exists():
        logger.info("Files in %s:", models_path)
        for f in sorted(models_path.iterdir()):
            if f.is_file():
                size = f.stat().st_size / 1e6
                logger.info("  %-45s %.2f MB", f.name, size)


# ======================================================================
# CLI
# ======================================================================


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Train anomaly detection models for Orbital SIGINT",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )

    p.add_argument(
        "--models-dir",
        default="models/anomaly",
        help="Output directory for trained models (default: models/anomaly)",
    )
    p.add_argument(
        "--model-type",
        choices=["all", "isolation_forest", "ocsvm", "autoencoder"],
        default="all",
        help="Which model type to train (default: all)",
    )
    p.add_argument(
        "--source-type",
        default=None,
        help="Restrict training data to a specific source type",
    )
    p.add_argument(
        "--version",
        default="v0.1",
        help="Model version string (default: v0.1)",
    )
    p.add_argument(
        "--limit",
        type=int,
        default=50000,
        help="Maximum observations to fetch (default: 50000)",
    )

    # Isolation Forest
    if_group = p.add_argument_group("Isolation Forest")
    if_group.add_argument(
        "--contamination",
        type=float,
        default=0.05,
        help="Expected anomaly fraction (default: 0.05)",
    )
    if_group.add_argument(
        "--n-estimators",
        type=int,
        default=200,
        help="Number of trees (default: 200)",
    )

    # OCSVM
    svm_group = p.add_argument_group("One-Class SVM")
    svm_group.add_argument(
        "--nu",
        type=float,
        default=0.05,
        help="Upper bound on training error fraction (default: 0.05)",
    )

    # Autoencoder
    ae_group = p.add_argument_group("Autoencoder")
    ae_group.add_argument(
        "--latent-dim",
        type=int,
        default=16,
        help="Latent space dimensionality (default: 16)",
    )
    ae_group.add_argument(
        "--epochs",
        type=int,
        default=100,
        help="Training epochs (default: 100)",
    )
    ae_group.add_argument(
        "--batch-size",
        type=int,
        default=256,
        help="Batch size (default: 256)",
    )

    # Export
    export_group = p.add_argument_group("Export")
    export_group.add_argument(
        "--export-onnx",
        action="store_true",
        help="Export models to ONNX after training",
    )
    export_group.add_argument(
        "--compile-hailo",
        action="store_true",
        help="Attempt Hailo HEF compilation after ONNX export",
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

    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        print("\nAborted.")
        sys.exit(130)


if __name__ == "__main__":
    main()
