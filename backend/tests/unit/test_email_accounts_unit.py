"""Unit tests for email account service and tenancy."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from modules.email_accounts.model import EmailAccount
from modules.email_accounts.repository import EmailAccountRepository
from modules.email_accounts.service import EmailAccountService


def test_validate_campaign_sender_rejects_cross_tenant_account():
    db = MagicMock()
    org_id = uuid.uuid4()
    other_org = uuid.uuid4()
    account_id = uuid.uuid4()

    with patch.object(
        EmailAccountRepository,
        "get_for_org",
        return_value=None,
    ):
        with pytest.raises(ValueError, match="not found"):
            EmailAccountService.validate_campaign_sender(
                db, org_id=other_org, email_account_id=account_id
            )


def test_resolve_sender_returns_none_without_account_id():
    db = MagicMock()
    assert (
        EmailAccountService.resolve_sender(
            db, org_id=uuid.uuid4(), email_account_id=None
        )
        is None
    )


def test_resolve_sender_returns_provider_for_active_account():
    db = MagicMock()
    org_id = uuid.uuid4()
    account = EmailAccount(
        id=uuid.uuid4(),
        organization_id=org_id,
        provider="gmail",
        email="sarah@example.com",
        display_name="Sarah",
        access_token_enc="enc",
        refresh_token_enc="enc",
        token_expiry=datetime.now(timezone.utc),
        is_active=True,
    )

    with patch.object(EmailAccountRepository, "get_for_org", return_value=account):
        provider = EmailAccountService.resolve_sender(
            db, org_id=org_id, email_account_id=account.id
        )

    assert provider is not None
    assert provider.__class__.__name__ == "GmailSender"
