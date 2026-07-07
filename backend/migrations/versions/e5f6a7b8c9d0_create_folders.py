"""create_folders

Adds the Lead List / Campaign / Playbook folder feature (see
docs/specs/lead-list-campaign-folders-spec.md):

* ``folders`` — flat, org-scoped containers (one per client/company).
* ``folder_members`` — per-folder visibility for AGENT/MEMBER roles;
  OWNER/ADMIN bypass this and see every folder in the org.
* nullable ``folder_id`` on ``lead_lists``, ``campaigns``, ``playbooks``
  (``ondelete=SET NULL`` — deleting a folder un-files its contents, it
  never deletes them).

Revision ID: e5f6a7b8c9d0
Revises: d2e3f4a5b6c7
Create Date: 2026-07-07

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e5f6a7b8c9d0"
down_revision: Union[str, Sequence[str], None] = "d2e3f4a5b6c7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "folders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id"),
            nullable=False,
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column(
            "created_by",
            sa.Uuid(),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "organization_id", "name", name="uq_folders_org_name"
        ),
    )
    op.create_index(
        op.f("ix_folders_organization_id"), "folders", ["organization_id"]
    )

    op.create_table(
        "folder_members",
        sa.Column(
            "folder_id",
            sa.Uuid(),
            sa.ForeignKey("folders.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        op.f("ix_folder_members_user_id"), "folder_members", ["user_id"]
    )

    for table in ("lead_lists", "campaigns", "playbooks"):
        op.add_column(
            table,
            sa.Column("folder_id", sa.Uuid(), nullable=True),
        )
        op.create_foreign_key(
            f"fk_{table}_folder_id",
            table,
            "folders",
            ["folder_id"],
            ["id"],
            ondelete="SET NULL",
        )
        op.create_index(
            op.f(f"ix_{table}_folder_id"), table, ["folder_id"]
        )


def downgrade() -> None:
    for table in ("lead_lists", "campaigns", "playbooks"):
        op.drop_index(op.f(f"ix_{table}_folder_id"), table_name=table)
        op.drop_constraint(f"fk_{table}_folder_id", table, type_="foreignkey")
        op.drop_column(table, "folder_id")

    op.drop_index(op.f("ix_folder_members_user_id"), table_name="folder_members")
    op.drop_table("folder_members")

    op.drop_index(op.f("ix_folders_organization_id"), table_name="folders")
    op.drop_table("folders")
