#!/usr/bin/env python3
"""Create an API key from the command line.

Usage examples::

    # Admin key (full access)
    python scripts/setup/create-api-key.py \\
        --user admin --role admin --description "Admin key"

    # Operator key (read + write)
    python scripts/setup/create-api-key.py \\
        --user operator1 --role operator

    # Viewer key with 1-year expiry
    python scripts/setup/create-api-key.py \\
        --user dashboard --role viewer --expires-days 365

    # List existing keys
    python scripts/setup/create-api-key.py --list
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
import os
import secrets
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dotenv import load_dotenv

load_dotenv()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Create or list API keys for Orbital SIGINT.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument(
        "--user", "-u",
        help="User name for the key owner (required for create)",
    )
    p.add_argument(
        "--role", "-r",
        choices=["admin", "operator", "viewer"],
        default="viewer",
        help="Role level (default: viewer)",
    )
    p.add_argument(
        "--description", "-d",
        default="",
        help="Optional description for the key",
    )
    p.add_argument(
        "--expires-days",
        type=int,
        default=None,
        help="Days until the key expires (default: never)",
    )
    p.add_argument(
        "--list",
        action="store_true",
        help="List all existing API keys instead of creating one",
    )
    p.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable debug logging",
    )
    return p


async def list_keys() -> None:
    """List all API keys from the database."""
    from services.db.engine import async_session_factory
    from sqlalchemy import text

    async with async_session_factory() as session:
        result = await session.execute(
            text(
                "SELECT key_id, key_prefix, user_name, role, description, "
                "       revoked, created_at, expires_at, last_used_at, "
                "       created_by "
                "FROM api_keys ORDER BY created_at DESC"
            ),
        )
        rows = result.fetchall()

    if not rows:
        print("No API keys found.")
        return

    print(f"API keys ({len(rows)}):\n")
    print(
        f"  {'Prefix':<10s} {'User':<16s} {'Role':<10s} "
        f"{'Revoked':<9s} {'Last Used':<20s} Description"
    )
    print(f"  {'-' * 10} {'-' * 16} {'-' * 10} {'-' * 9} {'-' * 20} {'-' * 20}")

    for r in rows:
        prefix = r.key_prefix or "?"
        user = (r.user_name or "")[:16]
        role = (r.role or "")[:10]
        revoked = "REVOKED" if r.revoked else "active"
        last_used = str(r.last_used_at or "never")[:19]
        desc = (r.description or "")[:30]
        print(f"  {prefix:<10s} {user:<16s} {role:<10s} {revoked:<9s} {last_used:<20s} {desc}")


async def create_key(args: argparse.Namespace) -> None:
    """Create a new API key and print it."""
    from services.db.engine import async_session_factory
    from sqlalchemy import text

    raw_key = secrets.token_urlsafe(32)
    key_hash = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    key_prefix = raw_key[:8]
    key_id = uuid.uuid4()

    expires_at = None
    if args.expires_days:
        expires_at = datetime.now(timezone.utc) + timedelta(days=args.expires_days)

    description = args.description or f"{args.role} key for {args.user}"

    async with async_session_factory() as session:
        await session.execute(
            text(
                "INSERT INTO api_keys "
                "(key_id, key_hash, key_prefix, user_name, role, "
                " description, expires_at, created_by) "
                "VALUES (:kid, :hash, :prefix, :user, :role, "
                " :desc, :expires, 'cli')"
            ),
            {
                "kid": key_id,
                "hash": key_hash,
                "prefix": key_prefix,
                "user": args.user,
                "role": args.role,
                "desc": description,
                "expires": expires_at,
            },
        )
        await session.commit()

    print()
    print("=" * 60)
    print("API Key Created")
    print("=" * 60)
    print(f"  User:        {args.user}")
    print(f"  Role:        {args.role}")
    print(f"  Key ID:      {key_id}")
    print(f"  Key prefix:  {key_prefix}")
    print(f"  Expires:     {expires_at.isoformat() if expires_at else 'never'}")
    print(f"  Description: {description}")
    print()
    print("  API Key (save this — shown once only):")
    print(f"  {raw_key}")
    print()
    print("  Usage:")
    print(f"    curl -H 'X-API-Key: {raw_key}' http://localhost:8768/api/v1/keys/me")
    print()


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    if args.list:
        try:
            asyncio.run(list_keys())
        except KeyboardInterrupt:
            print("\nAborted.")
            sys.exit(130)
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            sys.exit(1)
        return

    if not args.user:
        parser.error("--user is required when creating a key (use --list to list keys)")

    try:
        asyncio.run(create_key(args))
    except KeyboardInterrupt:
        print("\nAborted.")
        sys.exit(130)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
