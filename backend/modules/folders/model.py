"""Persistence models for the folders module.

Design decisions (see docs/specs/lead-list-campaign-folders-spec.md)
---------------------------------------------------------------------
* Folders are **flat** — no ``parent_id`` — one level per organization.
* A lead list / campaign / playbook belongs to **at most one** folder
  (``folder_id`` lives on those tables, not a join table here) — a folder
  is an ownership boundary, not a tag.
* ``folder_members`` grants AGENT/MEMBER visibility into a folder.
  OWNER/ADMIN bypass this and see every folder in the org (see
  ``modules.folders.service.FolderService.resolve_visible_folder_ids``).
* Deleting a folder never deletes its contents — see ``ondelete=SET NULL``
  on the ``folder_id`` columns on lead_lists/campaigns/playbooks.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, String, Table, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, BaseModel


folder_members = Table(
    "folder_members",
    Base.metadata,
    Column(
        "folder_id",
        ForeignKey("folders.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "user_id",
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "created_at",
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    ),
)


class Folder(BaseModel):
    """A flat, org-scoped container for lead lists, campaigns, playbooks."""

    __tablename__ = "folders"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id"),
        nullable=False,
        index=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"),
        nullable=True,
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(
        String(500), nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "organization_id", "name", name="uq_folders_org_name"
        ),
    )
