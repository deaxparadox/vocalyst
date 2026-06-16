"""add email_accounts table and campaign sender FK

Revision ID: a2b3c4d5e6f7
Revises: z1a2b3c4d5e6
Create Date: 2026-06-16

Stores Gmail OAuth connections per organisation for customer-owned outbound
email. Tokens are Fernet-encrypted at rest.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "a2b3c4d5e6f7"
down_revision: Union[str, Sequence[str], None] = "z1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "email_accounts",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False, server_default="gmail"),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("display_name", sa.String(255), nullable=True),
        sa.Column("access_token_enc", sa.Text(), nullable=False),
        sa.Column("refresh_token_enc", sa.Text(), nullable=False),
        sa.Column("token_expiry", sa.DateTime(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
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
            "provider",
            "email",
            name="uq_email_accounts_org_provider_email",
        ),
    )
    op.create_index(
        "ix_email_accounts_organization_id",
        "email_accounts",
        ["organization_id"],
    )

    op.add_column(
        "campaigns",
        sa.Column("email_account_id", sa.UUID(), nullable=True),
    )
    op.create_foreign_key(
        "fk_campaigns_email_account_id",
        "campaigns",
        "email_accounts",
        ["email_account_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_campaigns_email_account_id",
        "campaigns",
        ["email_account_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_campaigns_email_account_id", table_name="campaigns")
    op.drop_constraint("fk_campaigns_email_account_id", "campaigns", type_="foreignkey")
    op.drop_column("campaigns", "email_account_id")
    op.drop_index("ix_email_accounts_organization_id", table_name="email_accounts")
    op.drop_table("email_accounts")
