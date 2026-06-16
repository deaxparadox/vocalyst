"""create organization_email_settings table

Revision ID: b3c4d5e6f7a8
Revises: a2b3c4d5e6f7
Create Date: 2026-06-16

Adds the per-organization SES sender identity (sender_name + sender_email)
plus the AWS SES verification lifecycle columns. Additive only — no existing
email sending behaviour is changed by this migration.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "b3c4d5e6f7a8"
down_revision: Union[str, Sequence[str], None] = "a2b3c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "organization_email_settings",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("sender_name", sa.String(255), nullable=True),
        sa.Column("sender_email", sa.String(255), nullable=True),
        sa.Column(
            "verification_status",
            sa.String(16),
            nullable=False,
            server_default="not_verified",
        ),
        sa.Column("verification_requested_at", sa.DateTime(), nullable=True),
        sa.Column("last_verification_check_at", sa.DateTime(), nullable=True),
        sa.Column("verification_error", sa.Text(), nullable=True),
        sa.Column("verified_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            name="uq_organization_email_settings_org",
        ),
    )
    op.create_index(
        "ix_organization_email_settings_organization_id",
        "organization_email_settings",
        ["organization_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_organization_email_settings_organization_id",
        table_name="organization_email_settings",
    )
    op.drop_table("organization_email_settings")
