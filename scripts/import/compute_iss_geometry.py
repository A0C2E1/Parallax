#!/usr/bin/env python3
"""Compute ISS orbital geometry for historical reference events.

Fetches the current ISS TLE from CelesTrak, then iterates over every
historical event that lacks an ``iss_geometry`` JSONB value and computes
the full viewing geometry (slant range, elevation angle, observability
score, etc.).

Usage examples::

    # Process all events without geometry
    python scripts/import/compute_iss_geometry.py

    # Custom batch size
    python scripts/import/compute_iss_geometry.py --batch-size 200

    # Recompute a single event
    python scripts/import/compute_iss_geometry.py \\
        --event-id a1b2c3d4-e5f6-7890-abcd-ef1234567890

    # Force recompute (even if geometry exists)
    python scripts/import/compute_iss_geometry.py \\
        --event-id a1b2c3d4-... --force

    # Skip TLE fetch (use TLE from a previous run, or supply your own)
    python scripts/import/compute_iss_geometry.py --no-fetch-tle \\
        --tle1 "1 25544U ..." --tle2 "2 25544 ..."
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from uuid import UUID

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

from dotenv import load_dotenv

load_dotenv()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Compute ISS orbital geometry for historical events.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )

    mode = p.add_mutually_exclusive_group()
    mode.add_argument(
        "--event-id",
        type=str,
        default=None,
        help="Compute geometry for a single event (UUID)",
    )
    mode.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Number of events per database batch (default: 100)",
    )

    p.add_argument(
        "--force",
        action="store_true",
        help="Recompute even if geometry already exists (single-event mode only)",
    )

    tle = p.add_argument_group("TLE options")
    tle.add_argument(
        "--no-fetch-tle",
        action="store_true",
        help="Skip fetching TLE from CelesTrak (requires --tle1/--tle2)",
    )
    tle.add_argument("--tle1", type=str, default=None, help="TLE line 1")
    tle.add_argument("--tle2", type=str, default=None, help="TLE line 2")

    p.add_argument(
        "--verbose", "-v", action="store_true", help="Enable debug logging"
    )
    return p


async def run(args: argparse.Namespace) -> None:
    from services.db.engine import async_session_factory
    from services.normalization.iss_geometry_processor import ISSGeometryProcessor

    tle1 = args.tle1 if args.no_fetch_tle else None
    tle2 = args.tle2 if args.no_fetch_tle else None

    if args.no_fetch_tle and (not tle1 or not tle2):
        print(
            "Error: --no-fetch-tle requires both --tle1 and --tle2",
            file=sys.stderr,
        )
        sys.exit(1)

    processor = ISSGeometryProcessor(
        db_session_factory=async_session_factory,
        tle_line1=tle1,
        tle_line2=tle2,
    )

    if args.event_id:
        # ----- Single event mode -----
        event_uuid = UUID(args.event_id)
        print(f"Computing ISS geometry for event {event_uuid} ...")

        geometry = await processor.process_single(
            reference_event_id=event_uuid, force=args.force
        )

        print("\nResult:")
        for key, value in sorted(geometry.items()):
            print(f"  {key:30s} {value}")
    else:
        # ----- Batch mode -----
        print(
            f"Processing all events without ISS geometry "
            f"(batch_size={args.batch_size}) ..."
        )

        stats = await processor.process_all(batch_size=args.batch_size)

        print("\n" + "=" * 50)
        print("ISS Geometry Computation Complete")
        print("=" * 50)
        print(f"  Processed:  {stats['processed']}")
        print(f"  Success:    {stats['success']}")
        print(f"  Failed:     {stats['failed']}")
        print(f"  Stale TLE:  {stats['stale_tle']}")

        if stats["stale_tle"] > 0:
            print(
                f"\n  Note: {stats['stale_tle']} events had TLE epochs >30 days "
                f"from the event time. Geometry is approximate for these records."
            )


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)-5.5s [%(name)s] %(message)s",
    )

    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        print("\nAborted.")
        sys.exit(130)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
