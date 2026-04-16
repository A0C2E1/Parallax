"""Add audit_trail table and expand event status enum.

Revision ID: 002_audit_trail
Revises: 001_initial_schema
Create Date: 2026-04-15
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = "002_audit_trail"
down_revision = "001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Expand the status check constraint to include new workflow states
    op.drop_constraint("ck_candidate_event_status", "candidate_events", type_="check")
    op.create_check_constraint(
        "ck_candidate_event_status",
        "candidate_events",
        "status IN ('tentative', 'under_review', 'reviewed', 'dismissed', 'confirmed_historical_match', 'escalated')",
    )

    # Create audit_trail table
    op.create_table(
        "audit_trail",
        sa.Column("audit_id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.VARCHAR(50), nullable=False),
        sa.Column("operator_id", sa.VARCHAR(100), nullable=False),
        sa.Column("timestamp", postgresql.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("previous_status", sa.String(40), nullable=True),
        sa.Column("new_status", sa.String(40), nullable=True),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("metadata", postgresql.JSONB, nullable=True),
    )

    op.create_index("ix_audit_trail_event_timestamp", "audit_trail", ["event_id", "timestamp"])
    op.create_index("ix_audit_trail_event_id", "audit_trail", ["event_id"])

    # Add foreign key
    op.create_foreign_key(
        "fk_audit_trail_event",
        "audit_trail",
        "candidate_events",
        ["event_id"],
        ["event_id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint("fk_audit_trail_event", "audit_trail", type_="foreignkey")
    op.drop_index("ix_audit_trail_event_timestamp", table_name="audit_trail")
    op.drop_index("ix_audit_trail_event_id", table_name="audit_trail")
    op.drop_table("audit_trail")

    # Restore original status constraint
    op.drop_constraint("ck_candidate_event_status", "candidate_events", type_="check")
    op.create_check_constraint(
        "ck_candidate_event_status",
        "candidate_events",
        "status IN ('tentative', 'reviewed', 'dismissed', 'confirmed_historical_match')",
    )
