"""add_ai_call_campaign_id

Adds a nullable ``campaign_id`` foreign key to ``ai_calls`` so calls (and by
extension their transcripts, via ``ai_transcript_entries.call_id``) can be
attributed to the campaign that placed them, and from there to the
campaign's client folder (see
docs/specs/client-transcript-folders-spec.md).

Revision ID: f6a1b2c3d4e5
Revises: e5f6a7b8c9d0
Create Date: 2026-07-08 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f6a1b2c3d4e5"
down_revision: Union[str, Sequence[str], None] = "e5f6a7b8c9d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "ai_calls",
        sa.Column("campaign_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_ai_calls_campaign_id",
        "ai_calls",
        "campaigns",
        ["campaign_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_ai_calls_campaign_id"),
        "ai_calls",
        ["campaign_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_ai_calls_campaign_id"), table_name="ai_calls")
    op.drop_constraint("fk_ai_calls_campaign_id", "ai_calls", type_="foreignkey")
    op.drop_column("ai_calls", "campaign_id")
