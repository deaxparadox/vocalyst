"""Regression test: meeting confirmation emails must route through
EmailRoutingService, not be hardcoded to AWS SES.

Before this fix, ``send_meeting_confirmation`` called
``OrganizationEmailService.send_customer_email`` directly and
unconditionally, so every booking confirmation would fail outright for any
org running in Mailbox sending mode with no SES sender configured.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from common.email.meeting_confirmation import send_meeting_confirmation

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_meeting_confirmation_routes_through_email_routing_service():
    db = MagicMock()
    org_id = uuid.uuid4()

    with patch(
        "modules.email_routing.service.EmailRoutingService.send"
    ) as send_mock:
        ok = await send_meeting_confirmation(
            to_email="lead@example.com",
            to_name="Lead",
            slot=datetime.now(timezone.utc),
            meet_link="https://meet.example.com/abc",
            organizer_name="Acme Sales",
            org_id=org_id,
            db=db,
        )

    assert ok is True
    send_mock.assert_called_once()
    kwargs = send_mock.call_args.kwargs
    assert kwargs["to"] == "lead@example.com"


@pytest.mark.asyncio
async def test_meeting_confirmation_works_in_mailbox_mode_without_ses_configured():
    """The fix under test: this must succeed via the org's mailbox even
    when SES is entirely unconfigured, instead of failing outright."""
    db = MagicMock()
    org_id = uuid.uuid4()

    with (
        patch(
            "modules.email_routing.service.EmailRoutingService.get_mode",
            return_value="mailbox",
        ),
        patch(
            "modules.email_accounts.service.EmailAccountService.send_via_active_account"
        ) as mailbox_mock,
        patch(
            "modules.organization_email.service.OrganizationEmailService.send_customer_email"
        ) as ses_mock,
    ):
        ok = await send_meeting_confirmation(
            to_email="lead@example.com",
            to_name="Lead",
            slot=datetime.now(timezone.utc),
            meet_link=None,
            organizer_name="Acme Sales",
            org_id=org_id,
            db=db,
        )

    assert ok is True
    mailbox_mock.assert_called_once()
    ses_mock.assert_not_called()


@pytest.mark.asyncio
async def test_meeting_confirmation_returns_false_when_no_channel_configured():
    db = MagicMock()
    org_id = uuid.uuid4()

    with patch(
        "modules.email_routing.service.EmailRoutingService.get_mode",
        return_value=None,
    ):
        ok = await send_meeting_confirmation(
            to_email="lead@example.com",
            to_name="Lead",
            slot=datetime.now(timezone.utc),
            meet_link=None,
            organizer_name="Acme Sales",
            org_id=org_id,
            db=db,
        )

    assert ok is False
