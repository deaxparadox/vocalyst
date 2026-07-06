"""Unit tests for EmailRoutingService — the single mode-aware dispatch layer
for every application email flow (campaign sends, AI replies, meeting
confirmations)."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

import pytest

from modules.email_routing.service import EmailRoutingService
from modules.organization_email.model import OrganizationEmailSettings
from modules.email_accounts.providers.base import SentEmail

pytestmark = pytest.mark.unit


def _row(**overrides) -> OrganizationEmailSettings:
    defaults = dict(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        verification_status="not_verified",
        sending_mode=None,
    )
    defaults.update(overrides)
    return OrganizationEmailSettings(**defaults)


# --------------------------------------------------------------------- #
# get_mode / set_mode
# --------------------------------------------------------------------- #


def test_get_mode_returns_none_when_no_row():
    db = MagicMock()
    with patch(
        "modules.email_routing.service.OrganizationEmailRepository.get_for_org",
        return_value=None,
    ):
        assert EmailRoutingService.get_mode(db, uuid.uuid4()) is None


def test_get_mode_returns_stored_value():
    db = MagicMock()
    org_id = uuid.uuid4()
    row = _row(organization_id=org_id, sending_mode="mailbox")
    with patch(
        "modules.email_routing.service.OrganizationEmailRepository.get_for_org",
        return_value=row,
    ):
        assert EmailRoutingService.get_mode(db, org_id) == "mailbox"


def test_set_mode_rejects_invalid_value():
    db = MagicMock()
    with pytest.raises(ValueError, match="Invalid email sending mode"):
        EmailRoutingService.set_mode(db, uuid.uuid4(), "smtp")


def test_set_mode_creates_row_when_missing():
    db = MagicMock()
    org_id = uuid.uuid4()
    created = _row(organization_id=org_id, sending_mode="ses")

    with (
        patch(
            "modules.email_routing.service.OrganizationEmailRepository.get_for_org",
            return_value=None,
        ),
        patch(
            "modules.email_routing.service.OrganizationEmailRepository.create",
            return_value=created,
        ) as create_mock,
    ):
        result = EmailRoutingService.set_mode(db, org_id, "ses")

    assert result == "ses"
    create_mock.assert_called_once_with(db, org_id, sending_mode="ses")


def test_set_mode_updates_existing_row_without_touching_sender_fields():
    db = MagicMock()
    org_id = uuid.uuid4()
    existing = _row(
        organization_id=org_id,
        sender_name="Acme",
        sender_email="info@acme.com",
        verification_status="verified",
        sending_mode="ses",
    )

    with (
        patch(
            "modules.email_routing.service.OrganizationEmailRepository.get_for_org",
            return_value=existing,
        ),
        patch(
            "modules.email_routing.service.OrganizationEmailRepository.save",
            side_effect=lambda _db, row: row,
        ),
    ):
        result = EmailRoutingService.set_mode(db, org_id, "mailbox")

    assert result == "mailbox"
    # Switching mode never mutates the other channel's own state.
    assert existing.sender_email == "info@acme.com"
    assert existing.verification_status == "verified"


# --------------------------------------------------------------------- #
# send() dispatch
# --------------------------------------------------------------------- #


def test_send_dispatches_to_ses_when_mode_is_ses():
    db = MagicMock()
    org_id = uuid.uuid4()

    with (
        patch.object(EmailRoutingService, "get_mode", return_value="ses"),
        patch(
            "modules.organization_email.service.OrganizationEmailService.send_customer_email",
            return_value=SentEmail(message_id="<ses@example.com>"),
        ) as ses_mock,
        patch(
            "modules.email_accounts.service.EmailAccountService.send_via_active_account"
        ) as mailbox_mock,
    ):
        result = EmailRoutingService.send(
            db, org_id, to="lead@example.com", subject="Hi", text_body="Body"
        )

    ses_mock.assert_called_once()
    mailbox_mock.assert_not_called()
    assert result.message_id == "<ses@example.com>"


def test_send_dispatches_to_mailbox_when_mode_is_mailbox():
    db = MagicMock()
    org_id = uuid.uuid4()

    with (
        patch.object(EmailRoutingService, "get_mode", return_value="mailbox"),
        patch(
            "modules.email_accounts.service.EmailAccountService.send_via_active_account",
            return_value=SentEmail(message_id="<mailbox@example.com>"),
        ) as mailbox_mock,
        patch(
            "modules.organization_email.service.OrganizationEmailService.send_customer_email"
        ) as ses_mock,
    ):
        result = EmailRoutingService.send(
            db, org_id, to="lead@example.com", subject="Hi", text_body="Body"
        )

    mailbox_mock.assert_called_once()
    ses_mock.assert_not_called()
    assert result.message_id == "<mailbox@example.com>"


def test_send_raises_when_mode_unset():
    db = MagicMock()
    with patch.object(EmailRoutingService, "get_mode", return_value=None):
        with pytest.raises(ValueError, match="not configured"):
            EmailRoutingService.send(
                db, uuid.uuid4(), to="lead@example.com", subject="Hi", text_body="Body"
            )


def test_send_does_not_fall_back_across_modes_on_failure():
    """A mailbox send failure must not silently retry via SES, and vice
    versa — SES and Mailbox are mutually exclusive by design."""
    db = MagicMock()
    org_id = uuid.uuid4()

    with (
        patch.object(EmailRoutingService, "get_mode", return_value="mailbox"),
        patch(
            "modules.email_accounts.service.EmailAccountService.send_via_active_account",
            side_effect=RuntimeError("token revoked"),
        ),
        patch(
            "modules.organization_email.service.OrganizationEmailService.send_customer_email"
        ) as ses_mock,
    ):
        with pytest.raises(RuntimeError, match="token revoked"):
            EmailRoutingService.send(
                db, org_id, to="lead@example.com", subject="Hi", text_body="Body"
            )

    ses_mock.assert_not_called()
