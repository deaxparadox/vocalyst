"""Pydantic schemas for the org-wide email sending mode."""

from __future__ import annotations

from pydantic import BaseModel, field_validator

from modules.email_routing.service import SENDING_MODES


class EmailSendingModeOut(BaseModel):
    sending_mode: str | None = None


class EmailSendingModeUpdate(BaseModel):
    sending_mode: str

    @field_validator("sending_mode")
    @classmethod
    def _valid_mode(cls, v: str) -> str:
        if v not in SENDING_MODES:
            raise ValueError(f"sending_mode must be one of {SENDING_MODES}")
        return v
