#!/usr/bin/env python3
"""Import historical conflict datasets into the orbital-sigint database.

Usage examples::

    # ACLED bulk-export CSV
    python scripts/import/import_historical.py \\
        --file data/raw/acled_ukraine_2024.csv \\
        --format acled_csv \\
        --provenance acled_ukraine_2024

    # Kaggle missile dataset (auto-detect columns)
    python scripts/import/import_historical.py \\
        --file data/raw/kaggle_missile_attacks.csv \\
        --format kaggle_missile \\
        --provenance kaggle_ua_missiles \\
        --certainty reported

    # SIPRI JSON
    python scripts/import/import_historical.py \\
        --file data/raw/sipri_events.json \\
        --format sipri \\
        --provenance sipri_2024

    # Generic CSV with explicit column mapping
    python scripts/import/import_historical.py \\
        --file data/raw/custom.csv \\
        --format generic_csv \\
        --provenance custom_dataset \\
        --columns date=attack_date lat=latitude lon=longitude event_type=type

    # Dry-run (parse only, no database insert)
    python scripts/import/import_historical.py \\
        --file data/raw/acled.csv --format acled_csv \\
        --provenance test --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys

# Ensure project root is on sys.path
sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

from dotenv import load_dotenv

load_dotenv()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Import historical conflict datasets into orbital-sigint.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument(
        "--file", "-f", required=True, help="Path to the dataset file (CSV or JSON)"
    )
    p.add_argument(
        "--format",
        "-F",
        required=True,
        choices=["acled_csv", "kaggle_missile", "sipri", "generic_csv"],
        help="Dataset format type",
    )
    p.add_argument(
        "--provenance",
        "-p",
        required=True,
        help="Source provenance tag (e.g. 'kaggle_ukraine_missile_attacks')",
    )
    p.add_argument(
        "--certainty",
        "-c",
        default="reported",
        choices=["confirmed", "probable", "reported", "unverified"],
        help="Default certainty grade (default: reported)",
    )
    p.add_argument(
        "--columns",
        nargs="*",
        metavar="KEY=COL",
        help=(
            "Column mapping for generic_csv (e.g. date=attack_date lat=latitude "
            "lon=longitude event_type=type)"
        ),
    )
    p.add_argument(
        "--batch-size",
        type=int,
        default=500,
        help="Number of records per database batch insert (default: 500)",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse the file but do not insert into the database",
    )
    p.add_argument(
        "--verbose", "-v", action="store_true", help="Enable debug logging"
    )
    return p


def parse_column_mapping(pairs: list[str] | None) -> dict[str, str] | None:
    """Parse ``KEY=COL`` pairs into a dict."""
    if not pairs:
        return None
    mapping: dict[str, str] = {}
    for pair in pairs:
        if "=" not in pair:
            raise ValueError(f"Invalid column mapping (expected KEY=COL): {pair!r}")
        key, col = pair.split("=", 1)
        mapping[key.strip()] = col.strip()
    return mapping


async def run(args: argparse.Namespace) -> None:
    from services.sources.historical_etl import HistoricalETL
    from services.db.repository import insert_historical_events_batch
    from services.db.engine import async_session_factory

    etl = HistoricalETL()

    column_mapping = parse_column_mapping(args.columns)

    # ---- Parse ----
    print(f"Parsing {args.file} (format={args.format}) ...")
    events, skipped = etl.import_file(
        file_path=args.file,
        format_type=args.format,
        source_provenance=args.provenance,
        default_certainty=args.certainty,
        column_mapping=column_mapping,
    )
    print(f"  Parsed:  {len(events)} events")
    print(f"  Skipped: {skipped} rows (bad data / missing coords)")

    if not events:
        print("Nothing to import.")
        return

    if args.dry_run:
        print("\n[DRY RUN] No records inserted.")
        _print_sample(events)
        return

    # ---- Insert ----
    print(f"\nInserting into database (batch_size={args.batch_size}) ...")
    total_inserted = 0
    total_duplicates = 0

    async with async_session_factory() as session:
        for i in range(0, len(events), args.batch_size):
            batch = events[i : i + args.batch_size]
            inserted = await insert_historical_events_batch(session, batch)
            duplicates = len(batch) - inserted
            total_inserted += inserted
            total_duplicates += duplicates

            if args.verbose:
                print(
                    f"  Batch {i // args.batch_size + 1}: "
                    f"{inserted} inserted, {duplicates} duplicates"
                )

        await session.commit()

    # ---- Summary ----
    print("\n" + "=" * 50)
    print("Import complete")
    print("=" * 50)
    print(f"  File:       {args.file}")
    print(f"  Format:     {args.format}")
    print(f"  Provenance: {args.provenance}")
    print(f"  Certainty:  {args.certainty}")
    print(f"  Parsed:     {len(events)}")
    print(f"  Inserted:   {total_inserted}")
    print(f"  Duplicates: {total_duplicates}")
    print(f"  Skipped:    {skipped}")


def _print_sample(events: list, n: int = 3) -> None:
    """Print a few sample records for dry-run inspection."""
    print(f"\nSample records (first {min(n, len(events))}):")
    for evt in events[:n]:
        print(f"  [{evt.certainty_grade}] {evt.event_class:18s} "
              f"{evt.datetime.strftime('%Y-%m-%d')}  "
              f"({evt.lat:8.4f}, {evt.lon:9.4f})  "
              f"{evt.event_label[:60]}")


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)-5.5s [%(name)s] %(message)s",
    )

    try:
        asyncio.run(run(args))
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nAborted.")
        sys.exit(130)


if __name__ == "__main__":
    main()
