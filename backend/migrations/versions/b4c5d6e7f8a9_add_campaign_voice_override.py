"""add campaign voice override columns

Revision ID: b4c5d6e7f8a9
Revises: a3b4c5d6e7f8
Create Date: 2026-07-10

Adds an optional voice override to ``Campaign``, mirroring the columns
already on ``Playbook``. All nullable: ``NULL`` means "no override, inherit
the attached playbook's default voice" — the exact current behavior, so
this migration is additive and backfills nothing. See
docs/specs/multilingual-campaign-spec.md §11.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "b4c5d6e7f8a9"
down_revision: Union[str, Sequence[str], None] = "a3b4c5d6e7f8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "campaigns", sa.Column("voice_provider", sa.String(length=32), nullable=True)
    )
    op.add_column(
        "campaigns", sa.Column("voice_id", sa.String(length=64), nullable=True)
    )
    op.add_column(
        "campaigns", sa.Column("voice_name", sa.String(length=120), nullable=True)
    )
    op.add_column(
        "campaigns", sa.Column("voice_gender", sa.String(length=16), nullable=True)
    )
    op.add_column(
        "campaigns", sa.Column("voice_accent", sa.String(length=32), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("campaigns", "voice_accent")
    op.drop_column("campaigns", "voice_gender")
    op.drop_column("campaigns", "voice_name")
    op.drop_column("campaigns", "voice_id")
    op.drop_column("campaigns", "voice_provider")
