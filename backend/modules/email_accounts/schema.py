"""Pydantic schemas for email account management."""

from __future__ import annotations

from datetime import datetime
import uuid

from pydantic import BaseModel


class EmailAccountOut(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    provider: str
    email: str
    display_name: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CampaignSenderUpdate(BaseModel):
    email_account_id: uuid.UUID | None = None
