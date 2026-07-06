"""Regression test: AI auto-replies must route through EmailRoutingService,
not be hardcoded to AWS SES.

Before this fix, ``_smtp_send_reply`` called
``OrganizationEmailService.send_customer_email`` directly and
unconditionally — meaning every AI-generated reply to an inbound lead
message would fail outright for any org running in Mailbox sending mode
with no SES sender configured (a normal, intended configuration).
"""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

import pytest

from modules.campaign.email_conversation_service import _smtp_send_reply
from modules.email_accounts.providers.base import SentEmail

pytestmark = pytest.mark.unit


def test_smtp_send_reply_routes_through_email_routing_service():
    db = MagicMock()
    org_id = uuid.uuid4()

    with patch(
        "modules.email_routing.service.EmailRoutingService.send",
        return_value=SentEmail(message_id="<reply@example.com>"),
    ) as send_mock:
        result = _smtp_send_reply(
            db=db,
            org_id=org_id,
            to="lead@example.com",
            subject="Re: Hello",
            body="Thanks for reaching out",
            in_reply_to="<orig@example.com>",
            references="<orig@example.com>",
        )

    send_mock.assert_called_once()
    kwargs = send_mock.call_args.kwargs
    assert kwargs["to"] == "lead@example.com"
    assert kwargs["in_reply_to"] == "<orig@example.com>"
    assert kwargs["references"] == "<orig@example.com>"
    assert result["message_id"] == "<reply@example.com>"


def test_smtp_send_reply_works_in_mailbox_mode_without_ses_configured():
    """The fix under test: this must succeed via the org's mailbox even
    when SES is entirely unconfigured, instead of raising."""
    db = MagicMock()
    org_id = uuid.uuid4()

    with (
        patch(
            "modules.email_routing.service.EmailRoutingService.get_mode",
            return_value="mailbox",
        ),
        patch(
            "modules.email_accounts.service.EmailAccountService.send_via_active_account",
            return_value=SentEmail(message_id="<mailbox-reply@example.com>"),
        ) as mailbox_mock,
        patch(
            "modules.organization_email.service.OrganizationEmailService.send_customer_email"
        ) as ses_mock,
    ):
        result = _smtp_send_reply(
            db=db,
            org_id=org_id,
            to="lead@example.com",
            subject="Re: Hello",
            body="Thanks",
            in_reply_to="<orig@example.com>",
            references="<orig@example.com>",
        )

    mailbox_mock.assert_called_once()
    ses_mock.assert_not_called()
    assert result["message_id"] == "<mailbox-reply@example.com>"
