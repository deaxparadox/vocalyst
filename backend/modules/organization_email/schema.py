"""Pydantic schemas for organization email (SES sender) settings."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, field_validator


class OrganizationEmailSettingsOut(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    sender_name: str | None = None
    sender_email: str | None = None
    verification_status: str
    verification_requested_at: datetime | None = None
    last_verification_check_at: datetime | None = None
    verification_error: str | None = None
    verified_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class OrganizationEmailSettingsUpdate(BaseModel):
    sender_name: str
    sender_email: EmailStr

    @field_validator("sender_name")
    @classmethod
    def _name_not_blank(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            raise ValueError("sender_name must not be blank")
        if len(v) > 255:
            raise ValueError("sender_name must be at most 255 characters")
        return v


class VerificationStatusOut(BaseModel):
    verification_status: str
    verified: bool
    sender_email: str | None = None
    verification_requested_at: datetime | None = None
    last_verification_check_at: datetime | None = None
    verification_error: str | None = None
    verified_at: datetime | None = None


class OrganizationEmailTestSend(BaseModel):
    to_email: EmailStr


class OrganizationEmailTestSendOut(BaseModel):
    sent: bool = True
