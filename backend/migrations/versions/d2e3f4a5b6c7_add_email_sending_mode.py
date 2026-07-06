"""add organization_email_settings.sending_mode

Revision ID: d2e3f4a5b6c7
Revises: 1b0cfac12177
Create Date: 2026-07-06

Adds the org-wide email sending mode ("ses" | "mailbox" | NULL) that
``EmailRoutingService`` uses to pick between AWS SES and a connected
mailbox as the outbound channel for every application email flow.

Backfills existing orgs from their current state so already-configured
orgs are not silently locked out the moment mode gating goes live:

* Verified SES sender                          -> "ses"
* No verified SES sender, has an active mailbox -> "mailbox" (and if more
  than one mailbox is active for that org today — which the schema has
  always allowed — only the most recently updated one is kept active;
  the rest are marked inactive so the new one-mailbox-at-a-time
  invariant holds going forward)
* Neither configured                             -> left NULL (unset);
  correct, since there is nothing to preserve for these orgs
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "d2e3f4a5b6c7"
down_revision: Union[str, Sequence[str], None] = "1b0cfac12177"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "organization_email_settings",
        sa.Column("sending_mode", sa.String(16), nullable=True),
    )

    conn = op.get_bind()

    # 1) Verified SES sender -> "ses".
    conn.execute(
        sa.text(
            """
            UPDATE organization_email_settings
            SET sending_mode = 'ses'
            WHERE verification_status = 'verified'
            """
        )
    )

    # 2) No verified sender, has >=1 active mailbox -> "mailbox".
    #    Resolve pre-existing multi-mailbox orgs down to a single active
    #    row: keep the most recently updated active mailbox, deactivate
    #    the rest (they show up as "reconnect needed" in Settings).
    org_ids = conn.execute(
        sa.text(
            """
            SELECT DISTINCT ea.organization_id
            FROM email_accounts ea
            WHERE ea.is_active = true
              AND ea.organization_id NOT IN (
                  SELECT organization_id FROM organization_email_settings
                  WHERE verification_status = 'verified'
              )
            """
        )
    ).scalars().all()

    for org_id in org_ids:
        keeper_id = conn.execute(
            sa.text(
                """
                SELECT id FROM email_accounts
                WHERE organization_id = :org_id AND is_active = true
                ORDER BY updated_at DESC
                LIMIT 1
                """
            ),
            {"org_id": org_id},
        ).scalar_one()

        conn.execute(
            sa.text(
                """
                UPDATE email_accounts
                SET is_active = false
                WHERE organization_id = :org_id
                  AND is_active = true
                  AND id != :keeper_id
                """
            ),
            {"org_id": org_id, "keeper_id": keeper_id},
        )

        existing = conn.execute(
            sa.text(
                "SELECT id FROM organization_email_settings WHERE organization_id = :org_id"
            ),
            {"org_id": org_id},
        ).first()
        if existing is None:
            conn.execute(
                sa.text(
                    """
                    INSERT INTO organization_email_settings
                        (id, organization_id, verification_status, sending_mode, created_at, updated_at)
                    VALUES
                        (gen_random_uuid(), :org_id, 'not_verified', 'mailbox', now(), now())
                    """
                ),
                {"org_id": org_id},
            )
        else:
            conn.execute(
                sa.text(
                    "UPDATE organization_email_settings SET sending_mode = 'mailbox' WHERE organization_id = :org_id"
                ),
                {"org_id": org_id},
            )

    # 3) Everyone else (neither configured) stays NULL — no update needed.


def downgrade() -> None:
    op.drop_column("organization_email_settings", "sending_mode")
