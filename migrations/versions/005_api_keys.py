"""Add api_keys table for API key authentication.

Revision ID: 005_api_keys
Revises: 004_materialized_views
Create Date: 2026-04-16
"""

import hashlib
import secrets

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = "005_api_keys"
down_revision = "004_materialized_views"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "api_keys",
        sa.Column(
            "key_id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column("key_hash", sa.VARCHAR(64), nullable=False, unique=True),
        sa.Column("key_prefix", sa.VARCHAR(8), nullable=False, server_default=""),
        sa.Column("user_name", sa.VARCHAR(100), nullable=False),
        sa.Column(
            "role",
            sa.VARCHAR(20),
            nullable=False,
            server_default="viewer",
        ),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column(
            "revoked",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("FALSE"),
        ),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "expires_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "last_used_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=True,
        ),
        sa.Column("created_by", sa.VARCHAR(100), nullable=True),
    )

    # Index for fast lookup by hash (authentication hot path)
    op.create_index("ix_api_keys_key_hash", "api_keys", ["key_hash"], unique=True)

    # Check constraint on role
    op.create_check_constraint(
        "ck_api_keys_role",
        "api_keys",
        "role IN ('admin', 'operator', 'viewer')",
    )

    # Create bootstrap admin key
    # The raw key is printed to stdout during migration and never stored
    bootstrap_key = secrets.token_urlsafe(32)
    key_hash = hashlib.sha256(bootstrap_key.encode("utf-8")).hexdigest()
    key_prefix = bootstrap_key[:8]

    op.execute(
        sa.text(
            "INSERT INTO api_keys "
            "(key_hash, key_prefix, user_name, role, description, created_by) "
            "VALUES (:hash, :prefix, 'admin', 'admin', "
            "'Bootstrap admin key — rotate immediately', 'migration')"
        ).bindparams(hash=key_hash, prefix=key_prefix)
    )

    print()
    print("=" * 60)
    print("BOOTSTRAP ADMIN API KEY (save this — shown once only):")
    print(f"  {bootstrap_key}")
    print("=" * 60)
    print()


def downgrade() -> None:
    op.drop_constraint("ck_api_keys_role", "api_keys", type_="check")
    op.drop_index("ix_api_keys_key_hash", table_name="api_keys")
    op.drop_table("api_keys")
