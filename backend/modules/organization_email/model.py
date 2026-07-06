"""SQLAlchemy model for an organization's SES sender identity.

One row per organization. Holds the configured From identity
(``sender_name`` + ``sender_email``) and the AWS SES verification lifecycle
for that address. Sending is gated on ``verification_status == "verified"``.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database.base import BaseModel

# Verification status values.
STATUS_NOT_VERIFIED = "not_verified"
STATUS_PENDING = "pending"
STATUS_VERIFIED = "verified"
STATUS_FAILED = "failed"

VERIFICATION_STATUSES = (
    STATUS_NOT_VERIFIED,
    STATUS_PENDING,
    STATUS_VERIFIED,
    STATUS_FAILED,
)


class OrganizationEmailSettings(BaseModel):
    """One SES sender identity per organization."""

    __tablename__ = "organization_email_settings"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    sender_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sender_email: Mapped[str | None] = mapped_column(String(255), nullable=True)

    verification_status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=STATUS_NOT_VERIFIED,
    )

    # When the SES verify_email_identity request was last triggered.
    verification_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )
    # When we last polled SES for the identity's verification status.
    last_verification_check_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )
    # Last error message from a verify/check attempt (None when healthy).
    verification_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # When the identity first became verified.
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Org-wide email sending channel ("ses" | "mailbox" | NULL = unset).
    # Persisted here for migration simplicity (one row per org already
    # exists), but this column is owned at the service layer exclusively by
    # ``modules.email_routing.service.EmailRoutingService`` — read/write it
    # only through that service, never through ``OrganizationEmailService``.
    sending_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            name="uq_organization_email_settings_org",
        ),
    )
