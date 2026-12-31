"""Create the freshfiles_source and freshfiles_check tables

Revision ID: 001_freshfiles_source
Revises:
Create Date: 2026-12-31
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "001_freshfiles_source"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "freshfiles_source",
        sa.Column("resource_id", sa.UnicodeText, primary_key=True),
        sa.Column("source_url", sa.UnicodeText, nullable=False),
        sa.Column("headers", JSONB),
        sa.Column("frequency", sa.UnicodeText, nullable=False),
        sa.Column("user_id", sa.UnicodeText),
        sa.Column("latest_status", sa.UnicodeText),
        sa.Column("latest_error", sa.UnicodeText),
        sa.Column("content_hash", sa.UnicodeText),
        sa.Column("last_checked", sa.DateTime),
        sa.Column("last_changed", sa.DateTime),
        sa.Column("next_check", sa.DateTime),
        sa.Column("created", sa.DateTime, nullable=False),
        sa.Column("modified", sa.DateTime, nullable=False),
    )
    op.create_index("idx_freshfiles_source_next_check", "freshfiles_source", ["next_check"])
    op.create_table(
        "freshfiles_check",
        sa.Column("id", sa.UnicodeText, primary_key=True),
        sa.Column("resource_id", sa.UnicodeText, nullable=False),
        sa.Column("checked_at", sa.DateTime, nullable=False),
        sa.Column("status", sa.UnicodeText, nullable=False),
        sa.Column("error", sa.UnicodeText),
    )
    op.create_index("idx_freshfiles_check_resource_id", "freshfiles_check", ["resource_id"])


def downgrade():
    op.drop_table("freshfiles_check")
    op.drop_table("freshfiles_source")
