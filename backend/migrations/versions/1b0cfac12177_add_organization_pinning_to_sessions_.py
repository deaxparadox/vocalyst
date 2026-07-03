"""add organization pinning to sessions and users

Revision ID: 1b0cfac12177
Revises: 16779b7df169
Create Date: 2026-07-03 12:48:40.413344

Part of the Stage 2 fix for the 2026-07-02 multi-org tenant-resolution
incident (docs/INCIDENT_REPORT_2026-07-02.md): pins an explicit
organization to each login session instead of re-deriving "current org"
per request.

- sessions.organization_id: the org this specific login session is
  scoped to. Nullable because existing session rows predate this column
  and don't retroactively know their org — they're force-revoked as part
  of the Stage 4 rollout step instead of backfilled.
- users.last_organization_id: the org the user last EXPLICITLY selected
  (via POST /auth/select-organization), used only as the preferred
  default at next login. Nullable for users who have never switched.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1b0cfac12177'
down_revision: Union[str, Sequence[str], None] = '16779b7df169'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "sessions",
        sa.Column("organization_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_sessions_organization_id_organizations",
        "sessions",
        "organizations",
        ["organization_id"],
        ["id"],
    )

    op.add_column(
        "users",
        sa.Column("last_organization_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_users_last_organization_id_organizations",
        "users",
        "organizations",
        ["last_organization_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        "fk_users_last_organization_id_organizations", "users", type_="foreignkey"
    )
    op.drop_column("users", "last_organization_id")

    op.drop_constraint(
        "fk_sessions_organization_id_organizations", "sessions", type_="foreignkey"
    )
    op.drop_column("sessions", "organization_id")
