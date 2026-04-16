#!/usr/bin/env python3
"""Replay SigMF IQ recordings through the analysis pipeline.

Usage:
    python scripts/evaluation/replay_iq.py --list
    python scripts/evaluation/replay_iq.py --recording path/to/recording --speed 0
    python scripts/evaluation/replay_iq.py --recording path/to/recording --persist
    python scripts/evaluation/replay_iq.py --recording path/to/recording --verify-annotations
"""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from services.replay.iq_replay import IQReplayService


async def main(args):
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    service = IQReplayService(archive_dir=args.archive_dir)

    if args.list:
        recordings = service.list_recordings()
        print(f"Found {len(recordings)} recordings:")
        for r in recordings:
            print(
                f"  {r['name']}: {r['size_mb']:.1f}MB, "
                f"{r['center_freq_hz'] / 1e6:.1f}MHz, {r['hw']}, "
                f"{r['annotations']} annotations"
            )
        return

    if not args.recording:
        print("Error: --recording is required (or use --list)")
        sys.exit(1)

    if args.verify_annotations:
        results = await service.replay_with_annotations(args.recording)
        print(f"\nAnnotation verification for: {args.recording}")
        matched = sum(1 for r in results if r["matched"])
        print(f"  Matched: {matched}/{len(results)}")
        for r in results:
            status = "MATCH" if r["matched"] else "MISS"
            print(
                f"  [{status}] {r['annotation_label']}: "
                f"SNR={r.get('snr_db', '?')} dB, "
                f"signals={r.get('signals_detected', '?')}"
            )
        return

    observations = await service.replay(
        args.recording,
        segment_seconds=args.segment,
        speed=args.speed,
    )
    print(f"\nGenerated {len(observations)} observations")

    signals = [
        o for o in observations
        if (o.signal_summary or {}).get("signals_detected", 0) > 0
    ]
    print(f"Segments with signals: {len(signals)}/{len(observations)}")

    if signals:
        best = max(signals, key=lambda o: (o.signal_summary or {}).get("snr_db", 0))
        ss = best.signal_summary or {}
        print(
            f"Strongest detection: SNR={ss.get('snr_db', 0):.1f} dB, "
            f"peak={ss.get('peak_power_dbm', 0):.1f} dBm"
        )

    if args.persist:
        from dotenv import load_dotenv

        load_dotenv()
        from services.db.engine import async_session_factory
        from services.db.repository import insert_observations_batch

        async with async_session_factory() as session:
            ids = await insert_observations_batch(session, observations)
            await session.commit()
            print(f"Persisted {len(ids)} observations to database")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Replay SigMF IQ recordings")
    parser.add_argument("--list", action="store_true", help="List available recordings")
    parser.add_argument("--recording", help="Path to SigMF recording (without extension)")
    parser.add_argument(
        "--speed", type=float, default=0,
        help="Replay speed (0=instant, 1=real-time, 10=10x)",
    )
    parser.add_argument(
        "--segment", type=float, default=1.0,
        help="Analysis segment length in seconds",
    )
    parser.add_argument(
        "--persist", action="store_true",
        help="Persist observations to database",
    )
    parser.add_argument(
        "--verify-annotations", action="store_true",
        help="Compare detections against stored SigMF annotations",
    )
    parser.add_argument(
        "--archive-dir",
        default="/mnt/nexus-nas/orbital-sigint/raw/hackrf",
        help="SigMF archive directory",
    )
    args = parser.parse_args()
    asyncio.run(main(args))
