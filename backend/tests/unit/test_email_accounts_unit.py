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


def _active_account(org_id: uuid.UUID) -> EmailAccount:
    return EmailAccount(
        id=uuid.uuid4(),
        organization_id=org_id,
        provider="gmail",
        email="sales@acme.com",
        display_name="Acme Sales",
        access_token_enc="enc",
        refresh_token_enc="enc",
        token_expiry=datetime.now(timezone.utc),
        is_active=True,
    )


def test_get_active_account_delegates_to_repository():
    db = MagicMock()
    org_id = uuid.uuid4()
    account = _active_account(org_id)

    with patch.object(
        EmailAccountRepository, "get_active_for_org", return_value=account
    ) as repo_mock:
        result = EmailAccountService.get_active_account(db, org_id)

    repo_mock.assert_called_once_with(db, org_id)
    assert result is account


def test_send_via_active_account_raises_when_no_mailbox_connected():
    db = MagicMock()
    org_id = uuid.uuid4()

    with patch.object(EmailAccountRepository, "get_active_for_org", return_value=None):
        with pytest.raises(ValueError, match="No active mailbox"):
            EmailAccountService.send_via_active_account(
                db, org_id, to="lead@example.com", subject="Hi", text_body="Body"
            )


def test_send_via_active_account_sends_through_resolved_provider():
    db = MagicMock()
    org_id = uuid.uuid4()
    account = _active_account(org_id)
    fake_provider = MagicMock()

    with (
        patch.object(EmailAccountRepository, "get_active_for_org", return_value=account),
        patch(
            "modules.email_accounts.service.provider_for", return_value=fake_provider
        ),
    ):
        EmailAccountService.send_via_active_account(
            db, org_id, to="lead@example.com", subject="Hi", text_body="Body"
        )

    fake_provider.send_email.assert_called_once()
    assert fake_provider.send_email.call_args.kwargs["to"] == "lead@example.com"


def test_send_via_active_account_marks_inactive_and_reraises_on_failure():
    db = MagicMock()
    org_id = uuid.uuid4()
    account = _active_account(org_id)
    fake_provider = MagicMock()
    fake_provider.send_email.side_effect = RuntimeError("invalid_grant")

    with (
        patch.object(EmailAccountRepository, "get_active_for_org", return_value=account),
        patch(
            "modules.email_accounts.service.provider_for", return_value=fake_provider
        ),
        patch.object(EmailAccountRepository, "mark_inactive") as mark_inactive_mock,
    ):
        with pytest.raises(RuntimeError, match="invalid_grant"):
            EmailAccountService.send_via_active_account(
                db, org_id, to="lead@example.com", subject="Hi", text_body="Body"
            )

    mark_inactive_mock.assert_called_once_with(db, account)


def test_get_active_for_org_filters_by_org_and_active_flag():
    db = MagicMock()
    org_id = uuid.uuid4()
    query = db.query.return_value
    filtered = query.filter_by.return_value
    ordered = filtered.order_by.return_value
    ordered.first.return_value = "the-account"

    result = EmailAccountRepository.get_active_for_org(db, org_id)

    query.filter_by.assert_called_once_with(organization_id=org_id, is_active=True)
    assert result == "the-account"
