"""High-level email account operations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from common.logging import get_logger
from modules.calendar.encryption import encrypt_token
from modules.email_accounts.providers.base import EmailProvider
from modules.email_accounts.providers.factory import provider_for, smtp_fallback
from modules.email_accounts.repository import EmailAccountRepository

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

log = get_logger("email_accounts.service")

_PROVIDER_DISPLAY_NAMES = {"gmail": "Gmail", "microsoft": "Microsoft 365"}


class EmailAccountService:
    @staticmethod
    def list_accounts(db: "Session", org_id: uuid.UUID):
        return EmailAccountRepository.list_for_org(db, org_id)

    @staticmethod
    def get_account(db: "Session", org_id: uuid.UUID, account_id: uuid.UUID):
        return EmailAccountRepository.get_for_org(db, org_id, account_id)

    @staticmethod
    def get_active_account(db: "Session", org_id: uuid.UUID):
        """Return the org's single active mailbox (Mailbox sending mode), or None."""
        return EmailAccountRepository.get_active_for_org(db, org_id)

    @staticmethod
    def resolve_sender(
        db: "Session",
        *,
        org_id: uuid.UUID,
        email_account_id: uuid.UUID | None,
    ) -> EmailProvider | None:
        """Return a provider for the account, or None to use SMTP fallback."""
        if email_account_id is None:
            return None
        account = EmailAccountRepository.get_for_org(db, org_id, email_account_id)
        if account is None or not account.is_active:
            return None
        return provider_for(account, db=db)

    @staticmethod
    def send_via_sender(
        db: "Session",
        *,
        org_id: uuid.UUID,
        email_account_id: uuid.UUID | None,
        to: str,
        subject: str,
        text_body: str,
        html_body: str | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
    ):
        """Send using campaign/org mailbox, falling back to platform SMTP."""
        from modules.email_accounts.providers.base import SentEmail

        provider = EmailAccountService.resolve_sender(
            db, org_id=org_id, email_account_id=email_account_id
        )
        sender = provider if provider is not None else smtp_fallback()
        try:
            return sender.send_email(
                to=to,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
                in_reply_to=in_reply_to,
                references=references,
            )
        except Exception as exc:
            if provider is not None and email_account_id is not None:
                account = EmailAccountRepository.get_for_org(
                    db, org_id, email_account_id
                )
                if account is not None:
                    log.warning(
                        "email_accounts.send_failed",
                        email=account.email,
                        error=str(exc),
                    )
                    EmailAccountRepository.mark_inactive(db, account)
            raise

    @staticmethod
    def send_via_active_account(
        db: "Session",
        org_id: uuid.UUID,
        *,
        to: str,
        subject: str,
        text_body: str,
        html_body: str | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
    ):
        """Send via the org's single active connected mailbox.

        Called by ``EmailRoutingService`` when Mailbox is the org's chosen
        sending mode. Raises ``ValueError`` when no mailbox is connected.
        On a send failure the account is marked inactive (surfaces as
        "reconnect needed" in Settings) and the exception re-raised — there
        is no cross-mode fallback.
        """
        account = EmailAccountRepository.get_active_for_org(db, org_id)
        if account is None:
            raise ValueError(
                "No active mailbox connected for this organization. Connect "
                "a Gmail or Microsoft mailbox in Settings → Integrations."
            )
        provider = provider_for(account, db=db)
        try:
            return provider.send_email(
                to=to,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
                in_reply_to=in_reply_to,
                references=references,
            )
        except Exception as exc:
            log.warning(
                "email_accounts.send_via_active_account_failed",
                email=account.email,
                error=str(exc),
            )
            EmailAccountRepository.mark_inactive(db, account)
            raise

    @staticmethod
    def upsert_from_oauth(
        db: "Session",
        *,
        org_id: uuid.UUID,
        provider: str,
        email: str,
        access_token: str,
        refresh_token: str,
        token_expiry: datetime | None,
        display_name: str | None = None,
    ):
        return EmailAccountRepository.upsert(
            db,
            org_id=org_id,
            provider=provider,
            email=email,
            access_token_enc=encrypt_token(access_token),
            refresh_token_enc=encrypt_token(refresh_token or ""),
            token_expiry=token_expiry,
            display_name=display_name,
        )

    @staticmethod
    def delete_account(
        db: "Session", org_id: uuid.UUID, account_id: uuid.UUID
    ) -> bool:
        return EmailAccountRepository.delete_for_org(db, org_id, account_id)

    @staticmethod
    def test_connection(
        db: "Session",
        org_id: uuid.UUID,
        account_id: uuid.UUID,
        to_email: str,
    ) -> SentEmail:
        account = EmailAccountRepository.get_for_org(db, org_id, account_id)
        if account is None:
            raise ValueError("Email account not found")
        provider = provider_for(account, db=db)
        display_name = _PROVIDER_DISPLAY_NAMES.get(account.provider, account.provider)
        return provider.send_email(
            to=to_email,
            subject="Afficient — email connection test",
            text_body=(
                f"This is a test email confirming your {display_name} account is "
                "connected to Afficient for outbound campaign email."
            ),
        )

    @staticmethod
    def validate_campaign_sender(
        db: "Session",
        *,
        org_id: uuid.UUID,
        email_account_id: uuid.UUID | None,
    ) -> None:
        """Raise ValueError when the account is missing or cross-tenant."""
        if email_account_id is None:
            return
        account = EmailAccountRepository.get_for_org(db, org_id, email_account_id)
        if account is None:
            raise ValueError("Email account not found for this organization")
