"""High-level operations for an organization's SES sender identity.

Persists the sender identity, triggers AWS SES email-address verification,
polls SES for status, and sends customer-facing email via the org-scoped
SES SMTP relay.

AWS credentials are resolved by boto3 in the same order as the S3 client:
EC2/IAM role first, then ``AWS_ACCESS_KEY_ID`` / ``AWS_SECRET_ACCESS_KEY``
from settings. SES identity verification runs against ``AWS_REGION``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from common.email.org_sender_mailer import send_org_email
from common.logging import get_logger
from config.settings import settings
from modules.email_accounts.providers.base import SentEmail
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


@dataclass(frozen=True)
class OrgSender:
    """Verified org-scoped From identity for customer-facing email."""

    sender_name: str
    sender_email: str


_SETTINGS_URL_HINT = (
    "Configure and verify your organization sender email in Settings → Integrations."
)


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
    def _sender_not_ready_message(row: OrganizationEmailSettings | None) -> str:
        if row is None or not (row.sender_email or "").strip():
            return (
                "Organization sender email is not configured. "
                f"{_SETTINGS_URL_HINT}"
            )
        if not (row.sender_name or "").strip():
            return (
                "Organization sender name is required before sending email. "
                f"{_SETTINGS_URL_HINT}"
            )
        status = row.verification_status
        if status == STATUS_NOT_VERIFIED:
            return (
                "Organization sender email is not verified. "
                f"{_SETTINGS_URL_HINT}"
            )
        if status == STATUS_PENDING:
            return (
                "Organization sender email verification is pending. "
                "Complete verification in Settings before activating campaigns "
                "with email steps."
            )
        if status == STATUS_FAILED:
            detail = (row.verification_error or "").strip()
            suffix = f" ({detail})" if detail else ""
            return (
                "Organization sender email verification failed"
                f"{suffix}. {_SETTINGS_URL_HINT}"
            )
        if status != STATUS_VERIFIED:
            return (
                "Organization sender email is not ready to send. "
                f"{_SETTINGS_URL_HINT}"
            )
        return ""

    @staticmethod
    def resolve_sender(db: "Session", org_id: uuid.UUID) -> OrgSender:
        """Return the verified org From identity or raise ``ValueError``."""
        row = OrganizationEmailRepository.get_for_org(db, org_id)
        message = OrganizationEmailService._sender_not_ready_message(row)
        if message:
            raise ValueError(message)
        assert row is not None
        return OrgSender(
            sender_name=row.sender_name.strip(),
            sender_email=row.sender_email.strip().lower(),
        )

    @staticmethod
    def send_customer_email(
        db: "Session",
        org_id: uuid.UUID,
        *,
        to: str,
        subject: str,
        text_body: str,
        html_body: str | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
    ) -> SentEmail:
        """Send a customer-facing message as ``{sender_name} <{sender_email}>``."""
        sender = OrganizationEmailService.resolve_sender(db, org_id)
        recipient = to.strip()
        try:
            result = send_org_email(
                from_name=sender.sender_name,
                from_email=sender.sender_email,
                to=recipient,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
                in_reply_to=in_reply_to,
                references=references,
            )
        except Exception as exc:
            log.warning(
                "organization_email.customer_send_failed",
                org_id=str(org_id),
                from_email=sender.sender_email,
                to_email=recipient,
                error=str(exc),
            )
            raise RuntimeError(f"Customer email send failed: {exc}") from exc

        log.info(
            "organization_email.customer_sent",
            org_id=str(org_id),
            from_email=sender.sender_email,
            to_email=recipient,
        )
        return SentEmail(message_id=result.get("message_id", ""))

    @staticmethod
    def send_transactional_email(
        db: "Session",
        org_id: uuid.UUID,
        *,
        to: str,
        subject: str,
        text_body: str,
        html_body: str | None = None,
    ) -> bool:
        """Send platform transactional mail via the org's verified SES sender."""
        try:
            OrganizationEmailService.send_customer_email(
                db,
                org_id,
                to=to,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
            )
            return True
        except (ValueError, RuntimeError) as exc:
            log.warning(
                "organization_email.transactional_send_failed",
                org_id=str(org_id),
                to_email=to.strip(),
                error=str(exc),
            )
            return False

    @staticmethod
    def resolve_verified_org_id_for_user(
        db: "Session", user_id: uuid.UUID
    ) -> uuid.UUID | None:
        """Pick the best org with a verified sender for this user."""
        from modules.auth.membership_model import Membership
        from modules.auth.tenant import _ROLE_RANK, _STATUS_RANK

        memberships = (
            db.execute(
                select(Membership)
                .where(Membership.user_id == user_id)
                .order_by(_STATUS_RANK, _ROLE_RANK, Membership.created_at.desc())
            )
            .scalars()
            .all()
        )
        for membership in memberships:
            try:
                OrganizationEmailService.resolve_sender(db, membership.organization_id)
            except ValueError:
                continue
            return membership.organization_id
        return None

    @staticmethod
    def send_transactional_email_for_user(
        db: "Session",
        user_id: uuid.UUID,
        *,
        to: str,
        subject: str,
        text_body: str,
        html_body: str | None = None,
    ) -> bool:
        """Send transactional mail using the user's best verified org sender."""
        org_id = OrganizationEmailService.resolve_verified_org_id_for_user(
            db, user_id
        )
        if org_id is None:
            log.warning(
                "organization_email.transactional_no_verified_sender",
                user_id=str(user_id),
                to_email=to.strip(),
            )
            return False
        return OrganizationEmailService.send_transactional_email(
            db,
            org_id,
            to=to,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
        )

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

    @staticmethod
    def send_test_email(
        db: "Session",
        org_id: uuid.UUID,
        to_email: str,
    ) -> None:
        """Send a one-off test message using the org's verified sender identity."""
        sender = OrganizationEmailService.resolve_sender(db, org_id)
        recipient = to_email.strip().lower()
        subject = f"{sender.sender_name} — test email"
        text_body = (
            f"This is a test email from {sender.sender_name} "
            f"({sender.sender_email}) sent via Afficient.\n\n"
            "If you received this, your organization sender identity is "
            "configured correctly."
        )
        try:
            OrganizationEmailService.send_customer_email(
                db,
                org_id,
                to=recipient,
                subject=subject,
                text_body=text_body,
            )
        except ValueError:
            raise
        except RuntimeError as exc:
            raise RuntimeError(f"Test email send failed: {exc}") from exc
