"""Unit tests for campaign email sending via org SES sender."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

from modules.campaign.email_service import EmailService
from modules.email_accounts.providers.base import SentEmail


def test_send_email_uses_organization_email_service():
    db = MagicMock()
    org_id = uuid.uuid4()

    with (
        patch(
            "modules.organization_email.service.OrganizationEmailService.resolve_sender"
        ) as resolve_mock,
        patch(
            "modules.organization_email.service.OrganizationEmailService.send_customer_email",
            return_value=SentEmail(message_id="<msg@example.com>"),
        ) as send_mock,
    ):
        from modules.organization_email.service import OrgSender

        resolve_mock.return_value = OrgSender(
            sender_name="Acme",
            sender_email="info@acme.com",
        )
        result = EmailService.send_email(
            db,
            to="lead@example.com",
            subject_template="Hi {{firstName}}",
            body_template="Hello {{firstName}}",
            lead={"first_name": "Alex", "email": "lead@example.com"},
            org_id=org_id,
            email_account_id=uuid.uuid4(),
        )

    send_mock.assert_called_once()
    assert result["sent"] is True
    assert result["message_id"] == "<msg@example.com>"
    assert result["from_email"] == "info@acme.com"
    assert result["subject"] == "Hi Alex"


def test_send_email_reports_org_sender_errors():
    db = MagicMock()
    org_id = uuid.uuid4()

    with patch(
        "modules.organization_email.service.OrganizationEmailService.resolve_sender",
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
