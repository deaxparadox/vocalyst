"""Unit tests for EmailAccountService.test_connection's provider-aware copy."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

from modules.email_accounts.service import EmailAccountService


def _account(provider: str) -> MagicMock:
    account = MagicMock()
    account.provider = provider
    account.is_active = True
    return account


def test_connection_message_names_gmail_for_a_gmail_account():
    db = MagicMock()
    fake_provider = MagicMock()

    with (
        patch(
            "modules.email_accounts.service.EmailAccountRepository.get_for_org",
            return_value=_account("gmail"),
        ),
        patch(
            "modules.email_accounts.service.provider_for", return_value=fake_provider
        ),
    ):
        EmailAccountService.test_connection(db, uuid.uuid4(), uuid.uuid4(), "user@example.com")

    body = fake_provider.send_email.call_args.kwargs["text_body"]
    assert "Gmail" in body
    assert "Microsoft" not in body


def test_connection_message_names_microsoft_365_for_a_microsoft_account():
    """Before this fix, provider_for() dispatching to MicrosoftGraphSender
    still sent the hardcoded "your Gmail account" copy to Microsoft users —
    a direct regression introduced by registering the new provider."""
    db = MagicMock()
    fake_provider = MagicMock()

    with (
        patch(
            "modules.email_accounts.service.EmailAccountRepository.get_for_org",
            return_value=_account("microsoft"),
        ),
        patch(
            "modules.email_accounts.service.provider_for", return_value=fake_provider
        ),
    ):
        EmailAccountService.test_connection(db, uuid.uuid4(), uuid.uuid4(), "user@example.com")

    body = fake_provider.send_email.call_args.kwargs["text_body"]
    assert "Microsoft 365" in body
    assert "Gmail" not in body
