"""Add audit_log table for comprehensive audit logging.

Revision ID: 006_audit_log
Revises: 005_api_keys
Create Date: 2026-04-16

Separate from the existing audit_trail table (which tracks operator
workflow actions on candidate events). This table records ALL security-
relevant and state-changing operations system-wide.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = "006_audit_log"
down_revision = "005_api_keys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_log",
        sa.Column("audit_id", sa.VARCHAR(36), primary_key=True),
        sa.Column(
            "timestamp",
            postgresql.TIMESTAMP(timezone=True),
            nullable=False,
        ),
        sa.Column("action", sa.VARCHAR(200), nullable=False),
        sa.Column("username", sa.VARCHAR(100), nullable=False),
        sa.Column("role", sa.VARCHAR(20), nullable=False),
        sa.Column("resource_type", sa.VARCHAR(100), nullable=True),
        sa.Column("resource_id", sa.VARCHAR(100), nullable=True),
        sa.Column(
            "success",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("TRUE"),
        ),
        sa.Column("client_ip", sa.VARCHAR(45), nullable=True),
        sa.Column("user_agent", sa.VARCHAR(200), nullable=True),
        sa.Column("method", sa.VARCHAR(10), nullable=True),
        sa.Column("path", sa.VARCHAR(500), nullable=True),
        sa.Column("detail", postgresql.JSONB, nullable=True),
    )

    # Primary query path: recent events by time
    op.create_index(
        "ix_audit_log_timestamp", "audit_log", ["timestamp"],
    )
    # Filter by action
    op.create_index(
        "ix_audit_log_action", "audit_log", ["action"],
    )
    # Composite: time-range queries filtered by user
    op.create_index(
        "ix_audit_log_user_time", "audit_log", ["username", "timestamp"],
    )
    # Composite: time-range queries filtered by action
    op.create_index(
        "ix_audit_log_time_action", "audit_log", ["timestamp", "action"],
    )


def downgrade() -> None:
    op.drop_index("ix_audit_log_time_action", table_name="audit_log")
    op.drop_index("ix_audit_log_user_time", table_name="audit_log")
    op.drop_index("ix_audit_log_action", table_name="audit_log")
    op.drop_index("ix_audit_log_timestamp", table_name="audit_log")
    op.drop_table("audit_log")
