"""add last_login_at to users

Revision ID: 16779b7df169
Revises: c4d5e6f7a8b9
Create Date: 2026-07-03 12:22:28.695822

Tracks whether a user has ever authenticated before, so
activate_pending_memberships() only fires on a user's genuine first
login/reset (see docs/INCIDENT_REPORT_2026-07-02.md) instead of silently
reawakening dormant memberships in unrelated orgs on every subsequent
login.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '16779b7df169'
down_revision: Union[str, Sequence[str], None] = 'c4d5e6f7a8b9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "users",
        sa.Column("last_login_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "last_login_at")
