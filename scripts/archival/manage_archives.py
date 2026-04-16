#!/usr/bin/env python3
"""IPFS archive management CLI for Orbital SIGINT.

Usage examples::

    # Check IPFS daemon status and storage metrics
    python scripts/archival/manage_archives.py status

    # List sweep bundles with IPFS CIDs (most recent first)
    python scripts/archival/manage_archives.py list-sweeps --limit 20

    # List replay archives pinned on IPFS
    python scripts/archival/manage_archives.py list-archives

    # Create a replay archive for a date range
    python scripts/archival/manage_archives.py create \\
        --start 2024-01-01 --end 2024-03-31 \\
        --description "Q1 2024 analysis"

    # Verify integrity of an archived bundle by CID
    python scripts/archival/manage_archives.py verify QmXyz...

    # Download an archive to a local JSON file
    python scripts/archival/manage_archives.py download QmXyz... --output archive.json

    # Restore observations from an archive into the database
    python scripts/archival/manage_archives.py restore QmXyz...

    # Audit all pinned CIDs (classify as sweep/replay/unknown)
    python scripts/archival/manage_archives.py audit

    # Run retention cleanup (unpin expired sweep bundles)
    python scripts/archival/manage_archives.py cleanup

    # Trigger IPFS garbage collection
    python scripts/archival/manage_archives.py gc

    # Run full maintenance cycle (cleanup + budget check + GC)
    python scripts/archival/manage_archives.py maintenance
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("manage_archives")


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------


async def cmd_status(args: argparse.Namespace) -> None:
    """Print IPFS daemon status and storage metrics."""
    from services.archival.ipfs_client import get_ipfs_client
    from services.archival.pin_manager import PinManager

    client = get_ipfs_client()
    available = await client.is_available()

    print(f"IPFS daemon: {'online' if available else 'OFFLINE'}")

    if not available:
        print("  Cannot reach the IPFS API — is Kubo running?")
        print(f"  Expected at: {client.api_url}")
        return

    info = await client.get_node_info()
    print(f"  Peer ID:       {info.get('peer_id', '?')}")
    print(f"  Agent:         {info.get('agent', '?')}")
    print(f"  Protocols:     {info.get('protocols', 0)}")
    print()

    pm = PinManager()
    usage = await pm.get_storage_usage()
    print("Storage:")
    print(f"  Repo size:     {usage['repo_size_mb']:.1f} MB")
    print(f"  Repo max:      {usage['storage_max_mb']:.0f} MB")
    print(f"  Usage:         {usage['usage_pct']:.1f}%")
    print(f"  Budget:        {usage['budget_mb']:.0f} MB ({usage['budget_usage_pct']:.1f}% used)")
    print(f"  Pinned:        {usage['pinned_count']} objects")
    print()

    stats = client.get_stats()
    print("Client stats:")
    print(f"  Adds:          {stats['adds']}")
    print(f"  Gets:          {stats['gets']}")
    print(f"  Pins:          {stats['pins']}")
    print(f"  Failures:      {stats['failures']}")
    print(f"  Bytes stored:  {stats['bytes_stored_mb']:.2f} MB")


async def cmd_list_sweeps(args: argparse.Namespace) -> None:
    """List sweep records with IPFS CIDs from the database."""
    from services.db.engine import async_session_factory
    from sqlalchemy import text

    async with async_session_factory() as session:
        result = await session.execute(
            text(
                "SELECT sweep_id, started_at, completed_at, "
                "       metadata->>'ipfs_cid' AS cid, observation_count "
                "FROM sweep_records "
                "WHERE metadata->>'ipfs_cid' IS NOT NULL "
                "ORDER BY started_at DESC "
                "LIMIT :limit OFFSET :offset"
            ),
            {"limit": args.limit, "offset": args.offset},
        )
        rows = result.fetchall()

    if not rows:
        print("No archived sweeps found.")
        return

    print(f"Archived sweeps ({len(rows)}):\n")
    print(f"  {'Sweep ID':<32s}  {'Started':<20s}  {'Obs':>5s}  CID")
    print(f"  {'-' * 32}  {'-' * 20}  {'-' * 5}  {'-' * 24}")

    for row in rows:
        sweep_id = (row.sweep_id or "")[:32]
        started = str(row.started_at or "")[:19]
        obs = str(row.observation_count or 0)
        cid = (row.cid or "")[:24] + "..."
        print(f"  {sweep_id:<32s}  {started:<20s}  {obs:>5s}  {cid}")


async def cmd_list_archives(args: argparse.Namespace) -> None:
    """List replay archives pinned on IPFS."""
    from services.archival.replay_archive import ReplayArchiveBuilder

    builder = ReplayArchiveBuilder()
    archives = await builder.list_archives(scan_limit=args.limit)

    if not archives:
        print("No replay archives found.")
        return

    print(f"Replay archives ({len(archives)}):\n")

    for a in archives:
        archive_type = a.get("type", "?")
        time_start = a.get("time_start", "")[:10]
        time_end = a.get("time_end", "")[:10]
        obs = a.get("observation_count", 0)
        events = a.get("event_count", 0)
        hist = a.get("historical_count", 0)
        cid = a.get("cid", "")[:24]
        desc = a.get("description", "")[:40] or "(no description)"

        print(f"  [{archive_type:6s}] {time_start} to {time_end}")
        print(f"           {desc}")
        print(f"           {obs} obs, {events} events, {hist} historical")
        print(f"           CID: {cid}...")
        print()


async def cmd_create(args: argparse.Namespace) -> None:
    """Create a new replay archive and publish to IPFS."""
    from datetime import datetime, timezone

    from services.archival.replay_archive import ReplayArchiveBuilder
    from services.db.engine import async_session_factory

    time_start = datetime.fromisoformat(args.start).replace(tzinfo=timezone.utc)
    time_end = datetime.fromisoformat(args.end).replace(tzinfo=timezone.utc)

    if time_end <= time_start:
        print("Error: --end must be after --start", file=sys.stderr)
        sys.exit(1)

    description = args.description or f"Archive {args.start} to {args.end}"

    print(f"Creating replay archive:")
    print(f"  Range:       {time_start.isoformat()} to {time_end.isoformat()}")
    print(f"  Description: {description}")
    print()

    builder = ReplayArchiveBuilder()
    async with async_session_factory() as session:
        result = await builder.build_and_publish(
            session,
            time_start,
            time_end,
            description=description,
            include_historical=not args.no_historical,
        )

    print()
    print("=" * 50)
    print("Archive created")
    print("=" * 50)
    print(f"  CID:           {result.get('cid', 'FAILED — IPFS unavailable')}")
    print(f"  Size:          {result.get('size_kb', 0):.0f} KB")
    print(f"  Verified:      {result.get('verified', False)}")

    manifest = result.get("manifest", {})
    print(f"  Observations:  {manifest.get('observation_count', 0)}")
    print(f"  Events:        {manifest.get('event_count', 0)}")
    print(f"  Historical:    {manifest.get('historical_count', 0)}")
    print(f"  Sources:       {', '.join(manifest.get('source_types', []))}")
    print(f"  Content hash:  {manifest.get('content_hash', '')[:16]}...")


async def cmd_verify(args: argparse.Namespace) -> None:
    """Verify the integrity of an archived bundle."""
    from services.archival.bundles import BundleBuilder
    from services.archival.ipfs_client import get_ipfs_client

    client = get_ipfs_client()
    print(f"Fetching CID: {args.cid}...")

    data = await client.get_json(args.cid)
    if not data:
        print("FAILED: Could not retrieve content from IPFS")
        sys.exit(1)

    if not isinstance(data, dict) or "manifest" not in data:
        print("FAILED: Content is not a valid orbital-sigint bundle")
        sys.exit(1)

    builder = BundleBuilder()
    valid, msg = builder.verify_bundle(data)

    manifest = data["manifest"]
    print()
    print(f"  Bundle type:   {manifest.get('archive_type', 'sweep')}")
    print(f"  System:        {manifest.get('system', '?')}")
    print(f"  Observations:  {manifest.get('observation_count', 0)}")
    print(f"  Events:        {manifest.get('event_count', 0)}")
    print(f"  Content hash:  {manifest.get('content_hash', '')[:16]}...")
    print(f"  Created:       {manifest.get('created_at', '?')}")
    print()
    print(f"Verification:    {'PASS' if valid else 'FAIL'}")
    print(f"  {msg}")

    if not valid:
        sys.exit(1)


async def cmd_download(args: argparse.Namespace) -> None:
    """Download an archive from IPFS to a local file."""
    from services.archival.ipfs_client import get_ipfs_client

    client = get_ipfs_client()
    print(f"Downloading CID: {args.cid}...")

    data = await client.get_bytes(args.cid)
    if not data:
        print("FAILED: Could not retrieve content from IPFS")
        sys.exit(1)

    output = Path(args.output)
    output.write_bytes(data)

    print(f"  Saved to: {output}")
    print(f"  Size:     {len(data) / 1024:.0f} KB")


async def cmd_restore(args: argparse.Namespace) -> None:
    """Restore observations from an IPFS archive into the database."""
    from services.archival.archiver import SweepArchiver
    from services.db.engine import async_session_factory

    archiver = SweepArchiver()
    print(f"Restoring from CID: {args.cid}...")

    async with async_session_factory() as session:
        count = await archiver.restore_and_import(args.cid, session)
        await session.commit()

    print()
    if count > 0:
        print(f"Restored {count} observations into the database.")
    else:
        print("No observations restored (archive not found, integrity failure, or empty).")
        sys.exit(1)


async def cmd_audit(args: argparse.Namespace) -> None:
    """Audit all pinned CIDs and classify by type."""
    from services.archival.pin_manager import PinManager

    pm = PinManager()
    print(f"Scanning pinned CIDs (limit {args.limit})...\n")

    result = await pm.audit_pins(scan_limit=args.limit)

    print(f"Pin audit:")
    print(f"  Total pinned:  {result['total']}")
    print(f"  Sweep bundles: {result['sweep']}")
    print(f"  Replay archives: {result['replay']}")
    print(f"  Unknown:       {result['unknown']}")

    if result["sweep_cids"]:
        print(f"\nSweep bundles ({result['sweep']}):")
        for e in result["sweep_cids"][:10]:
            print(f"  {e['sweep_id'][:24]:<24s}  {e['observation_count']:>5d} obs  {e['cid'][:20]}...")

    if result["replay_cids"]:
        print(f"\nReplay archives ({result['replay']}):")
        for e in result["replay_cids"][:10]:
            desc = e.get("description", "")[:30] or "(no description)"
            print(f"  {e.get('time_start', '')[:10]} to {e.get('time_end', '')[:10]}  {desc}  {e['cid'][:20]}...")


async def cmd_cleanup(args: argparse.Namespace) -> None:
    """Unpin sweep bundles older than the retention period."""
    from services.archival.pin_manager import PinManager
    from services.db.engine import async_session_factory

    retention = int(os.environ.get("IPFS_SWEEP_RETENTION_DAYS", "7"))
    pm = PinManager(sweep_retention_days=retention)

    print(f"Running retention cleanup (retention={retention} days)...")

    async with async_session_factory() as session:
        result = await pm.cleanup_expired_sweeps(session)

    print()
    print(f"Cleanup complete:")
    print(f"  Unpinned:  {result['unpinned']}")
    print(f"  Skipped:   {result['skipped']}")
    print(f"  Errors:    {result['errors']}")
    print(f"  Cutoff:    {result['cutoff']}")


async def cmd_gc(args: argparse.Namespace) -> None:
    """Trigger IPFS garbage collection."""
    from services.archival.pin_manager import PinManager

    pm = PinManager()
    print("Running IPFS garbage collection...")

    result = await pm.run_gc()

    if result["success"]:
        print("Garbage collection completed successfully.")
    else:
        print(f"Garbage collection failed: {result.get('error', 'unknown')}")
        sys.exit(1)


async def cmd_maintenance(args: argparse.Namespace) -> None:
    """Run the full maintenance cycle: cleanup + budget enforcement + GC."""
    from services.archival.pin_manager import PinManager
    from services.db.engine import async_session_factory

    retention = int(os.environ.get("IPFS_SWEEP_RETENTION_DAYS", "7"))
    budget = float(os.environ.get("IPFS_MAX_STORAGE_GB", "50"))
    pm = PinManager(sweep_retention_days=retention, max_storage_gb=budget)

    print(f"Running full maintenance (retention={retention}d, budget={budget}GB)...")
    print()

    async with async_session_factory() as session:
        result = await pm.run_maintenance(session)

    cleanup = result["cleanup"]
    budget_result = result["budget"]
    gc = result["gc"]
    usage = result["usage"]

    print("=" * 50)
    print("Maintenance complete")
    print("=" * 50)
    print(f"  Cleanup:    {cleanup['unpinned']} unpinned, {cleanup['errors']} errors")
    print(f"  Budget:     {'over — evicted ' + str(budget_result['freed_count']) if budget_result['over_budget'] else 'within budget'}")
    print(f"  GC:         {'OK' if gc['success'] else 'FAILED'}")
    print(f"  Storage:    {usage['repo_size_mb']:.1f} MB / {usage['budget_mb']:.0f} MB ({usage['budget_usage_pct']:.1f}%)")
    print(f"  Pins:       {usage['pinned_count']}")


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="IPFS archive management for Orbital SIGINT.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")

    sub = p.add_subparsers(dest="command", metavar="COMMAND")

    # status
    sub.add_parser("status", help="Show IPFS daemon status and storage metrics")

    # list-sweeps
    sp = sub.add_parser("list-sweeps", help="List archived sweep bundles")
    sp.add_argument("--limit", type=int, default=20, help="Max rows (default: 20)")
    sp.add_argument("--offset", type=int, default=0, help="Pagination offset")

    # list-archives
    sp = sub.add_parser("list-archives", help="List replay archives on IPFS")
    sp.add_argument("--limit", type=int, default=100, help="Max CIDs to scan (default: 100)")

    # create
    sp = sub.add_parser("create", help="Create a new replay archive")
    sp.add_argument("--start", required=True, help="Start date (ISO-8601, e.g. 2024-01-01)")
    sp.add_argument("--end", required=True, help="End date (ISO-8601, e.g. 2024-03-31)")
    sp.add_argument("--description", "-d", default="", help="Archive description")
    sp.add_argument("--no-historical", action="store_true", help="Exclude historical events")

    # verify
    sp = sub.add_parser("verify", help="Verify integrity of an archived bundle")
    sp.add_argument("cid", help="IPFS CID to verify")

    # download
    sp = sub.add_parser("download", help="Download an archive to a local file")
    sp.add_argument("cid", help="IPFS CID to download")
    sp.add_argument("--output", "-o", default="archive.json", help="Output file (default: archive.json)")

    # restore
    sp = sub.add_parser("restore", help="Restore observations from an archive into the database")
    sp.add_argument("cid", help="IPFS CID to restore from")

    # audit
    sp = sub.add_parser("audit", help="Audit pinned CIDs (classify as sweep/replay/unknown)")
    sp.add_argument("--limit", type=int, default=500, help="Max CIDs to scan (default: 500)")

    # cleanup
    sub.add_parser("cleanup", help="Unpin sweep bundles past retention period")

    # gc
    sub.add_parser("gc", help="Trigger IPFS garbage collection")

    # maintenance
    sub.add_parser("maintenance", help="Full maintenance: cleanup + budget + GC")

    return p


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    handlers = {
        "status": cmd_status,
        "list-sweeps": cmd_list_sweeps,
        "list-archives": cmd_list_archives,
        "create": cmd_create,
        "verify": cmd_verify,
        "download": cmd_download,
        "restore": cmd_restore,
        "audit": cmd_audit,
        "cleanup": cmd_cleanup,
        "gc": cmd_gc,
        "maintenance": cmd_maintenance,
    }

    try:
        asyncio.run(handlers[args.command](args))
    except KeyboardInterrupt:
        print("\nAborted.")
        sys.exit(130)
    except Exception as exc:
        logger.error("Command failed: %s", exc, exc_info=args.verbose)
        sys.exit(1)


if __name__ == "__main__":
    main()
