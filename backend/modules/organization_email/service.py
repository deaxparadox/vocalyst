"""High-level operations for an organization's SES sender identity.

Phase 1 scope: persist the sender identity, trigger AWS SES email-address
verification, and poll SES for the current verification status. No outbound
email sending is wired here yet (that is Phase 2).

AWS credentials are resolved by boto3 in the same order as the S3 client:
EC2/IAM role first, then ``AWS_ACCESS_KEY_ID`` / ``AWS_SECRET_ACCESS_KEY``
from settings. SES identity verification runs against ``AWS_REGION``.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from common.logging import get_logger
from config.settings import settings
from modules.organization_email.model import (
    STATUS_FAILED,
    STATUS_NOT_VERIFIED,
    STATUS_PENDING,
    STATUS_VERIFIED,
    OrganizationEmailSettings,
)
from modules.organization_email.repository import OrganizationEmailRepository

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

log = get_logger("organization_email.service")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# Maps AWS SES VerificationStatus values to our internal enum.
_SES_STATUS_MAP = {
    "Success": STATUS_VERIFIED,
    "Pending": STATUS_PENDING,
    "Failed": STATUS_FAILED,
    "TemporaryFailure": STATUS_FAILED,
    "NotStarted": STATUS_NOT_VERIFIED,
}


def _ses_client():
    """Build a boto3 SES client using the configured region/credentials."""
    import boto3

    kwargs: dict[str, Any] = {"region_name": settings.AWS_REGION}
    if settings.AWS_ACCESS_KEY_ID:
        kwargs["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
    if settings.AWS_SECRET_ACCESS_KEY:
        kwargs["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY
    return boto3.client("ses", **kwargs)


class OrganizationEmailService:
    """SES sender identity management for one organization."""

    @staticmethod
    def get_settings(
        db: "Session", org_id: uuid.UUID
    ) -> OrganizationEmailSettings | None:
        """Return the org's email settings row, or None when never configured."""
        return OrganizationEmailRepository.get_for_org(db, org_id)

    @staticmethod
    def save_settings(
        db: "Session",
        *,
        org_id: uuid.UUID,
        sender_name: str,
        sender_email: str,
    ) -> OrganizationEmailSettings:
        """Create or update the sender identity.

        Changing the ``sender_email`` resets the verification lifecycle back to
        ``not_verified`` since the new address must be verified independently.
        """
        sender_email = sender_email.strip().lower()
        sender_name = sender_name.strip()

        row = OrganizationEmailRepository.get_for_org(db, org_id)
        if row is None:
            return OrganizationEmailRepository.create(
                db,
                org_id,
                sender_name=sender_name,
                sender_email=sender_email,
                verification_status=STATUS_NOT_VERIFIED,
            )

        email_changed = (row.sender_email or "").lower() != sender_email
        row.sender_name = sender_name
        row.sender_email = sender_email
        if email_changed:
            row.verification_status = STATUS_NOT_VERIFIED
            row.verified_at = None
            row.verification_requested_at = None
            row.last_verification_check_at = None
            row.verification_error = None
        return OrganizationEmailRepository.save(db, row)

    @staticmethod
    def trigger_verification(
        db: "Session", org_id: uuid.UUID
    ) -> OrganizationEmailSettings:
        """Ask AWS SES to send a verification email to ``sender_email``.

        Raises ``ValueError`` when no sender email is configured. SES client
        errors are surfaced as ``RuntimeError`` and also recorded on the row.
        """
        row = OrganizationEmailRepository.get_for_org(db, org_id)
        if row is None or not row.sender_email:
            raise ValueError("No sender email configured for this organization")

        if row.verification_status == STATUS_VERIFIED:
            return row

        try:
            client = _ses_client()
            client.verify_email_identity(EmailAddress=row.sender_email)
        except Exception as exc:  # boto/ClientError or config error
            row.verification_status = STATUS_FAILED
            row.verification_error = str(exc)[:1000]
            OrganizationEmailRepository.save(db, row)
            log.warning(
                "organization_email.verify_failed",
                org_id=str(org_id),
                email=row.sender_email,
                error=str(exc),
            )
            raise RuntimeError(f"SES verification request failed: {exc}") from exc

        row.verification_status = STATUS_PENDING
        row.verification_requested_at = _utcnow()
        row.verification_error = None
        OrganizationEmailRepository.save(db, row)
        log.info(
            "organization_email.verify_requested",
            org_id=str(org_id),
            email=row.sender_email,
        )
        return row

    @staticmethod
    def check_verification_status(
        db: "Session", org_id: uuid.UUID
    ) -> OrganizationEmailSettings:
        """Poll AWS SES for the identity's current verification status.

        Updates ``verification_status`` / ``verified_at`` from the SES result.
        Raises ``ValueError`` when no sender email is configured.
        """
        row = OrganizationEmailRepository.get_for_org(db, org_id)
        if row is None or not row.sender_email:
            raise ValueError("No sender email configured for this organization")

        try:
            client = _ses_client()
            resp = client.get_identity_verification_attributes(
                Identities=[row.sender_email]
            )
        except Exception as exc:
            row.last_verification_check_at = _utcnow()
            row.verification_error = str(exc)[:1000]
            OrganizationEmailRepository.save(db, row)
            log.warning(
                "organization_email.check_failed",
                org_id=str(org_id),
                email=row.sender_email,
                error=str(exc),
            )
            raise RuntimeError(f"SES status check failed: {exc}") from exc

        attrs = (resp.get("VerificationAttributes") or {}).get(row.sender_email)
        ses_status = (attrs or {}).get("VerificationStatus")
        mapped = _SES_STATUS_MAP.get(ses_status, STATUS_NOT_VERIFIED)

        row.last_verification_check_at = _utcnow()
        row.verification_error = None
        if mapped == STATUS_VERIFIED:
            row.verification_status = STATUS_VERIFIED
            if row.verified_at is None:
                row.verified_at = _utcnow()
        else:
            row.verification_status = mapped
            if mapped != STATUS_VERIFIED:
                row.verified_at = None

        OrganizationEmailRepository.save(db, row)
        log.info(
            "organization_email.status_checked",
            org_id=str(org_id),
            email=row.sender_email,
            ses_status=ses_status,
            mapped=mapped,
        )
        return row
