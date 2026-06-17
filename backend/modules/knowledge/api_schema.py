"""Request / response schemas for the knowledge API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator


class CreateWebsiteSourceInput(BaseModel):
    website_url: str = Field(..., min_length=3, max_length=2048)
    name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    crawl_limit: int | None = Field(default=None, ge=1, le=500)

    @field_validator("name", "description", mode="before")
    @classmethod
    def _strip_optional_strings(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("website_url", mode="before")
    @classmethod
    def _strip_website_url(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class KnowledgeSourceOut(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    description: str | None = None
    source_type: str
    status: str
    extra_data: dict[str, Any] | None = None
    document_count: int = 0
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class KnowledgeSourceListResponse(BaseModel):
    sources: list[KnowledgeSourceOut]


class KnowledgeJobResponse(BaseModel):
    source: KnowledgeSourceOut
    task_id: str | None = None
