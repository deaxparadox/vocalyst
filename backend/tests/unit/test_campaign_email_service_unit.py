"""Unit tests for campaign email sending via EmailRoutingService.

Sending is delegated entirely to ``EmailRoutingService.send`` — there is no
cross-mode fallback (a broken mailbox does not fall back to SES, and vice
versa), so these tests mock the routing service directly rather than the
individual SES/mailbox providers.
"""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

from modules.campaign.email_service import EmailService
from modules.email_accounts.providers.base import SentEmail


def test_send_email_delegates_to_email_routing_service():
    db = MagicMock()
    org_id = uuid.uuid4()

    with (
        patch(
            "modules.email_routing.service.EmailRoutingService.send",
            return_value=SentEmail(message_id="<msg@example.com>"),
        ) as send_mock,
        patch(
            "modules.email_routing.service.EmailRoutingService.get_mode",
            return_value="ses",
        ),
        patch(
            "modules.organization_email.service.OrganizationEmailService.resolve_sender"
        ) as resolve_mock,
    ):
        from modules.organization_email.service import OrgSender

        resolve_mock.return_value = OrgSender(
            sender_name="Acme", sender_email="info@acme.com"
        )
        result = EmailService.send_email(
            db,
            to="lead@example.com",
            subject_template="Hi {{firstName}}",
            body_template="Hello {{firstName}}",
            lead={"first_name": "Alex", "email": "lead@example.com"},
            org_id=org_id,
        )

    send_mock.assert_called_once()
    kwargs = send_mock.call_args.kwargs
    assert kwargs["to"] == "lead@example.com"
    assert kwargs["subject"] == "Hi Alex"
    assert result["sent"] is True
    assert result["message_id"] == "<msg@example.com>"
    assert result["from_email"] == "info@acme.com"


def test_send_email_reports_routing_errors_without_raising():
    db = MagicMock()
    org_id = uuid.uuid4()

    with patch(
        "modules.email_routing.service.EmailRoutingService.send",
        side_effect=ValueError("Organization sender email is not verified."),
    ):
        result = EmailService.send_email(
            db,
            to="lead@example.com",
            subject_template="Hi",
            body_template="Body",
            lead={},
            org_id=org_id,
        )

    assert result["sent"] is False
    assert "not verified" in (result["error"] or "")


def test_send_email_requires_org_context():
    db = MagicMock()

    result = EmailService.send_email(
        db,
        to="lead@example.com",
        subject_template="Hi",
        body_template="Body",
        lead={},
        org_id=None,
    )

    assert result["sent"] is False
    assert "organization context" in (result["error"] or "").lower()


def test_send_email_mailbox_mode_uses_active_account_for_display():
    db = MagicMock()
    org_id = uuid.uuid4()
    account = MagicMock()
    account.email = "sales@acme.com"
    account.display_name = "Acme Sales"

    with (
        patch(
            "modules.email_routing.service.EmailRoutingService.send",
            return_value=SentEmail(message_id="<gmail-msg@acme.com>"),
        ) as send_mock,
        patch(
            "modules.email_routing.service.EmailRoutingService.get_mode",
            return_value="mailbox",
        ),
        patch(
            "modules.email_accounts.service.EmailAccountService.get_active_account",
            return_value=account,
        ),
    ):
        result = EmailService.send_email(
            db,
            to="lead@example.com",
            subject_template="Hi",
            body_template="Body",
            lead={},
            org_id=org_id,
        )

    send_mock.assert_called_once()
    assert result["sent"] is True
    assert result["from_email"] == "sales@acme.com"
    assert result["from_name"] == "Acme Sales"


def test_send_email_logs_stale_sender_field_without_using_it_for_routing():
    """A campaign's stored email_account_id that no longer matches the org's
    active mailbox must not block or redirect the send — the org's actual
    active mailbox is always authoritative in Mailbox mode."""
    db = MagicMock()
    org_id = uuid.uuid4()
    stale_account_id = uuid.uuid4()
    active_account = MagicMock()
    active_account.id = uuid.uuid4()
    active_account.email = "current@acme.com"
    active_account.display_name = None

    with (
        patch(
            "modules.email_routing.service.EmailRoutingService.send",
            return_value=SentEmail(message_id="<msg@acme.com>"),
        ),
        patch(
            "modules.email_routing.service.EmailRoutingService.get_mode",
            return_value="mailbox",
        ),
        patch(
            "modules.email_accounts.service.EmailAccountService.get_active_account",
            return_value=active_account,
        ),
    ):
        result = EmailService.send_email(
            db,
            to="lead@example.com",
            subject_template="Hi",
            body_template="Body",
            lead={},
            org_id=org_id,
            email_account_id=stale_account_id,
        )

    assert result["sent"] is True
    assert result["from_email"] == "current@acme.com"
