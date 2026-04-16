#!/usr/bin/env python3
"""CSI Training Data Collection Tool.

Collects labeled WiFi CSI data from ESP32-S3 nodes for training presence
detection, motion anomaly, and environment fingerprinting models.

Capture sessions:

1. ``empty``            — No one in the space (baseline)
2. ``present_static``   — Person sitting still
3. ``present_moving``   — Person walking through the area
4. ``present_multiple`` — Multiple people present
5. ``change_object``    — New large object placed in space
6. ``change_door``      — Door opened / closed

Usage::

    # Fixed-duration session
    python scripts/training/collect_csi_data.py \\
        --session empty --duration 300 --node esp32-csi-01

    # Interactive mode (operator controls via prompts)
    python scripts/training/collect_csi_data.py --interactive

    # Merge all collected sessions into one training set
    python scripts/training/collect_csi_data.py --merge
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("csi_collector")

# ======================================================================
# Label definitions
# ======================================================================

LABELS: dict[str, dict] = {
    "empty": {
        "description": "No one in sensing area",
        "presence": 0,
        "motion": 0,
        "env_change": 0,
    },
    "present_static": {
        "description": "Person sitting still",
        "presence": 1,
        "motion": 0,
        "env_change": 0,
    },
    "present_moving": {
        "description": "Person walking / moving",
        "presence": 1,
        "motion": 1,
        "env_change": 0,
    },
    "present_multiple": {
        "description": "Multiple people",
        "presence": 1,
        "motion": 1,
        "env_change": 0,
    },
    "change_object": {
        "description": "New large object placed in space",
        "presence": 0,
        "motion": 0,
        "env_change": 1,
    },
    "change_door": {
        "description": "Door state changed",
        "presence": 0,
        "motion": 0,
        "env_change": 1,
    },
}


# ======================================================================
# Collector
# ======================================================================


class CSIDataCollector:
    """Runs labeled CSI data capture sessions."""

    def __init__(self, output_dir: str = "data/csi_training") -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        from services.normalization.csi_features import CSIFeatureExtractor

        self.extractor = CSIFeatureExtractor()

    # ------------------------------------------------------------------
    # Single session
    # ------------------------------------------------------------------

    async def collect_session(
        self,
        label: str,
        duration_seconds: int = 120,
        node_filter: str | None = None,
        window_size: int = 50,
    ) -> dict:
        """Capture a labeled session.

        Reads CSI observations from the database in near-real-time,
        extracts feature windows, and saves labeled numpy arrays.
        """
        if label not in LABELS:
            raise ValueError(
                f"Unknown label '{label}'. Valid: {list(LABELS.keys())}"
            )

        from services.db.engine import async_session_factory
        from services.db.repository import get_observations
        from services.normalization.csi_features import CSIFrame

        label_info = LABELS[label]
        session_id = f"{label}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        logger.info("=== Session: %s ===", session_id)
        logger.info("Label: %s — %s", label, label_info["description"])
        logger.info("Duration: %ds, Window: %d frames", duration_seconds, window_size)
        logger.info("Starting in 3 s …")
        await asyncio.sleep(3)

        all_features: list[np.ndarray] = []
        all_labels: list[dict] = []
        frame_buf: dict[str, list[CSIFrame]] = {}
        sample_count = 0
        t0 = time.time()

        while time.time() - t0 < duration_seconds:
            async with async_session_factory() as session:
                obs_list = await get_observations(
                    session, source_type="wifi_csi", limit=100
                )

                for obs in obs_list:
                    if node_filter and node_filter not in (obs.source_name or ""):
                        continue

                    ss = obs.signal_summary if isinstance(obs.signal_summary, dict) else {}
                    frame = self.extractor.parse_observation_to_frame(ss)
                    if frame is None:
                        continue

                    node = frame.node_id
                    frame_buf.setdefault(node, []).append(frame)

                    if len(frame_buf[node]) >= window_size:
                        window = frame_buf[node][-window_size:]
                        features = self.extractor.extract_all(window, node)
                        all_features.append(features)
                        all_labels.append(
                            {
                                "label": label,
                                "presence": label_info["presence"],
                                "motion": label_info["motion"],
                                "env_change": label_info["env_change"],
                                "node_id": node,
                                "timestamp": datetime.now(timezone.utc).isoformat(),
                                "window_size": window_size,
                                "session_id": session_id,
                            }
                        )
                        sample_count += 1
                        frame_buf[node] = frame_buf[node][-window_size:]

            elapsed = time.time() - t0
            logger.info(
                "  %.0fs / %ds — %d samples", elapsed, duration_seconds, sample_count
            )
            await asyncio.sleep(1.0)

        return self._save_session(
            session_id, label, label_info, all_features, all_labels,
            duration_seconds, window_size, list(frame_buf.keys()),
        )

    # ------------------------------------------------------------------
    # Interactive mode
    # ------------------------------------------------------------------

    async def interactive_session(self) -> None:
        """Operator-controlled capture with keyboard prompts."""
        logger.info("=== Interactive CSI Collection ===")
        for name, info in LABELS.items():
            logger.info("  %-20s %s", name, info["description"])

        while True:
            print("\nLabel (or 'quit'): ", end="", flush=True)
            label = input().strip().lower()
            if label == "quit":
                break
            if label not in LABELS:
                print(f"Unknown. Valid: {list(LABELS.keys())}")
                continue

            print("Duration [120]: ", end="", flush=True)
            dur_str = input().strip()
            dur = int(dur_str) if dur_str else 120

            await self.collect_session(label, dur)

        logger.info("Interactive collection complete.")

    # ------------------------------------------------------------------
    # Merge sessions
    # ------------------------------------------------------------------

    def merge_sessions(self, output_name: str = "merged") -> Path | None:
        """Merge all session directories into a single training set."""
        all_features: list[np.ndarray] = []
        all_labels: list[dict] = []

        for d in sorted(self.output_dir.iterdir()):
            feat_path = d / "features.npy"
            label_path = d / "labels.json"
            if not (d.is_dir() and feat_path.exists() and label_path.exists()):
                continue
            feats = np.load(feat_path)
            with open(label_path) as f:
                labels = json.load(f)
            all_features.append(feats)
            all_labels.extend(labels)
            logger.info("  %s: %d samples", d.name, feats.shape[0])

        if not all_features:
            logger.warning("No sessions to merge")
            return None

        merged = np.concatenate(all_features)
        out = self.output_dir / output_name
        out.mkdir(exist_ok=True)

        np.save(out / "features.npy", merged)
        with open(out / "labels.json", "w") as f:
            json.dump(all_labels, f, indent=2)

        presence = np.array([l["presence"] for l in all_labels])
        motion = np.array([l["motion"] for l in all_labels])
        np.save(out / "presence_labels.npy", presence)
        np.save(out / "motion_labels.npy", motion)

        logger.info(
            "Merged: %s (%d samples)", merged.shape, len(all_labels)
        )
        logger.info(
            "  Presence: %d positive, %d negative",
            int(presence.sum()),
            int((1 - presence).sum()),
        )
        logger.info(
            "  Motion: %d positive, %d negative",
            int(motion.sum()),
            int((1 - motion).sum()),
        )
        return out

    # ------------------------------------------------------------------
    # Persistence helpers
    # ------------------------------------------------------------------

    def _save_session(
        self,
        session_id: str,
        label: str,
        label_info: dict,
        features: list[np.ndarray],
        labels: list[dict],
        duration: int,
        window_size: int,
        nodes: list[str],
    ) -> dict:
        shape = (0, 0)
        if features:
            arr = np.stack(features)
            shape = arr.shape
            path = self.output_dir / session_id
            path.mkdir(exist_ok=True)

            np.save(path / "features.npy", arr)
            with open(path / "labels.json", "w") as f:
                json.dump(labels, f, indent=2)
            with open(path / "metadata.json", "w") as f:
                json.dump(
                    {
                        "session_id": session_id,
                        "label": label,
                        "label_info": label_info,
                        "duration_seconds": duration,
                        "sample_count": len(labels),
                        "feature_dim": shape[1],
                        "window_size": window_size,
                        "nodes": nodes,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    },
                    f,
                    indent=2,
                )
            logger.info("Saved: %s (%d samples, %s)", path, len(labels), shape)
        else:
            logger.warning("No samples collected — is CSI data flowing?")

        return {
            "session_id": session_id,
            "samples": len(labels),
            "features_shape": shape,
        }


# ======================================================================
# CLI
# ======================================================================


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="CSI Training Data Collection",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--session", choices=list(LABELS.keys()), help="Session label")
    p.add_argument("--duration", type=int, default=120, help="Duration (s)")
    p.add_argument("--node", default=None, help="Filter by node_id substring")
    p.add_argument("--window", type=int, default=50, help="Window size (frames)")
    p.add_argument("--interactive", action="store_true", help="Interactive mode")
    p.add_argument("--merge", action="store_true", help="Merge all sessions")
    p.add_argument("--output-dir", default="data/csi_training")
    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    collector = CSIDataCollector(output_dir=args.output_dir)

    if args.merge:
        collector.merge_sessions()
    elif args.interactive:
        asyncio.run(collector.interactive_session())
    elif args.session:
        asyncio.run(
            collector.collect_session(
                args.session, args.duration, args.node, args.window
            )
        )
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
