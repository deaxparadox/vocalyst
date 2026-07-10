"""add campaign language column

Revision ID: a3b4c5d6e7f8
Revises: f6a1b2c3d4e5
Create Date: 2026-07-10

Adds ``campaigns.language`` — the campaign's single declared operating
language (BCP-47 code), which drives the whole execution pipeline (voice
STT/TTS today; email/LinkedIn/future-channel authoring is language-agnostic
at the dispatch layer). See docs/specs/multilingual-campaign-spec.md.

``NOT NULL`` with ``server_default='en'`` so every existing campaign
backfills to English with no behavior change.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "a3b4c5d6e7f8"
down_revision: Union[str, Sequence[str], None] = "f6a1b2c3d4e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "campaigns",
        sa.Column(
            "language",
            sa.String(length=10),
            nullable=False,
            server_default="en",
        ),
    )


def downgrade() -> None:
    op.drop_column("campaigns", "language")
