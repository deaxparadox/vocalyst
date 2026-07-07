"""Request / response schemas for the folders API."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class FolderOut(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    description: str | None = None
    lead_list_count: int = 0
    campaign_count: int = 0
    playbook_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class FolderListResponse(BaseModel):
    folders: list[FolderOut]


class CreateFolderInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)


class UpdateFolderInput(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)


class FolderMemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str


class FolderMembersResponse(BaseModel):
    members: list[FolderMemberOut]


class AddFolderMemberInput(BaseModel):
    user_id: uuid.UUID


# ---------------------------------------------------------------------------
# Folder contents — a thin cross-module summary so the folder detail view
# doesn't need three separate round trips just to render.
# ---------------------------------------------------------------------------


class FolderItemSummary(BaseModel):
    id: uuid.UUID
    name: str


class FolderContentsResponse(BaseModel):
    folder: FolderOut
    lead_lists: list[FolderItemSummary]
    campaigns: list[FolderItemSummary]
    playbooks: list[FolderItemSummary]


class DeleteFolderResponse(BaseModel):
    """Counts of items un-filed by the delete, for the confirmation UI."""

    lead_list_count: int
    campaign_count: int
    playbook_count: int
