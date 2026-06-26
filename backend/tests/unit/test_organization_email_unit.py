"""Unit tests for the organization SES sender identity service."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

import pytest

from modules.organization_email.model import (
    STATUS_FAILED,
    STATUS_NOT_VERIFIED,
    STATUS_PENDING,
    STATUS_VERIFIED,
    OrganizationEmailSettings,
)
from modules.organization_email.repository import OrganizationEmailRepository
from modules.organization_email.service import OrganizationEmailService
from modules.email_accounts.providers.base import SentEmail


def _row(**overrides) -> OrganizationEmailSettings:
    defaults = dict(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        sender_name="Nolimit Gaming",
        sender_email="info@nolimitgaming.bet",
        verification_status=STATUS_NOT_VERIFIED,
    )
    defaults.update(overrides)
    return OrganizationEmailSettings(**defaults)


def test_save_settings_creates_when_missing():
    db = MagicMock()
    org_id = uuid.uuid4()
    created = _row(organization_id=org_id)

    with (
        patch.object(OrganizationEmailRepository, "get_for_org", return_value=None),
        patch.object(
            OrganizationEmailRepository, "create", return_value=created
        ) as create_mock,
    ):
        result = OrganizationEmailService.save_settings(
            db,
            org_id=org_id,
            sender_name="Nolimit Gaming",
            sender_email="INFO@nolimitgaming.bet",
        )

    assert result is created
    # Email is normalised to lowercase on create.
    _, kwargs = create_mock.call_args
    assert kwargs["sender_email"] == "info@nolimitgaming.bet"
    assert kwargs["verification_status"] == STATUS_NOT_VERIFIED


def test_save_settings_resets_verification_when_email_changes():
    db = MagicMock()
    org_id = uuid.uuid4()
    existing = _row(
        organization_id=org_id,
        sender_email="old@nolimitgaming.bet",
        verification_status=STATUS_VERIFIED,
    )

    with (
        patch.object(
            OrganizationEmailRepository, "get_for_org", return_value=existing
        ),
        patch.object(
            OrganizationEmailRepository, "save", side_effect=lambda _db, row: row
        ),
    ):
        result = OrganizationEmailService.save_settings(
            db,
            org_id=org_id,
            sender_name="Nolimit Gaming",
            sender_email="new@nolimitgaming.bet",
        )

    assert result.sender_email == "new@nolimitgaming.bet"
    assert result.verification_status == STATUS_NOT_VERIFIED
    assert result.verified_at is None


def test_save_settings_keeps_verification_when_email_unchanged():
    db = MagicMock()
    org_id = uuid.uuid4()
    existing = _row(
        organization_id=org_id,
        sender_email="info@nolimitgaming.bet",
        verification_status=STATUS_VERIFIED,
    )

    with (
        patch.object(
            OrganizationEmailRepository, "get_for_org", return_value=existing
        ),
        patch.object(
            OrganizationEmailRepository, "save", side_effect=lambda _db, row: row
        ),
    ):
        result = OrganizationEmailService.save_settings(
            db,
            org_id=org_id,
            sender_name="Nolimit Renamed",
            sender_email="info@nolimitgaming.bet",
        )

    assert result.verification_status == STATUS_VERIFIED


def test_trigger_verification_requires_sender_email():
    db = MagicMock()
    with patch.object(
        OrganizationEmailRepository, "get_for_org", return_value=None
    ):
        with pytest.raises(ValueError, match="No sender email"):
            OrganizationEmailService.trigger_verification(db, uuid.uuid4())


def test_trigger_verification_sets_pending_and_calls_ses():
    db = MagicMock()
    org_id = uuid.uuid4()
    row = _row(organization_id=org_id, verification_status=STATUS_NOT_VERIFIED)
    ses = MagicMock()

    with (
        patch.object(OrganizationEmailRepository, "get_for_org", return_value=row),
        patch.object(
            OrganizationEmailRepository, "save", side_effect=lambda _db, r: r
        ),
        patch(
            "modules.organization_email.service._ses_client", return_value=ses
        ),
    ):
        result = OrganizationEmailService.trigger_verification(db, org_id)

    ses.verify_email_identity.assert_called_once_with(
        EmailAddress="info@nolimitgaming.bet"
    )
    assert result.verification_status == STATUS_PENDING
    assert result.verification_requested_at is not None


def test_trigger_verification_records_failure():
    db = MagicMock()
    org_id = uuid.uuid4()
    row = _row(organization_id=org_id)
    ses = MagicMock()
    ses.verify_email_identity.side_effect = RuntimeError("SES boom")

    with (
        patch.object(OrganizationEmailRepository, "get_for_org", return_value=row),
        patch.object(
            OrganizationEmailRepository, "save", side_effect=lambda _db, r: r
        ),
        patch(
            "modules.organization_email.service._ses_client", return_value=ses
        ),
    ):
        with pytest.raises(RuntimeError, match="SES verification request failed"):
            OrganizationEmailService.trigger_verification(db, org_id)

    assert row.verification_status == STATUS_FAILED
    assert "SES boom" in (row.verification_error or "")


def test_check_verification_status_maps_success_to_verified():
    db = MagicMock()
    org_id = uuid.uuid4()
    row = _row(organization_id=org_id, verification_status=STATUS_PENDING)
    ses = MagicMock()
    ses.get_identity_verification_attributes.return_value = {
        "VerificationAttributes": {
            "info@nolimitgaming.bet": {"VerificationStatus": "Success"}
        }
    }

    with (
        patch.object(OrganizationEmailRepository, "get_for_org", return_value=row),
        patch.object(
            OrganizationEmailRepository, "save", side_effect=lambda _db, r: r
        ),
        patch(
            "modules.organization_email.service._ses_client", return_value=ses
        ),
    ):
        result = OrganizationEmailService.check_verification_status(db, org_id)

    assert result.verification_status == STATUS_VERIFIED
    assert result.verified_at is not None
    assert result.last_verification_check_at is not None


def test_check_verification_status_maps_pending():
    db = MagicMock()
    org_id = uuid.uuid4()
    row = _row(organization_id=org_id, verification_status=STATUS_PENDING)
    ses = MagicMock()
    ses.get_identity_verification_attributes.return_value = {
        "VerificationAttributes": {
            "info@nolimitgaming.bet": {"VerificationStatus": "Pending"}
        }
    }

    with (
        patch.object(OrganizationEmailRepository, "get_for_org", return_value=row),
        patch.object(
            OrganizationEmailRepository, "save", side_effect=lambda _db, r: r
        ),
        patch(
            "modules.organization_email.service._ses_client", return_value=ses
        ),
    ):
        result = OrganizationEmailService.check_verification_status(db, org_id)

    assert result.verification_status == STATUS_PENDING
    assert result.verified_at is None


def test_send_test_email_requires_verified_sender():
    db = MagicMock()
    org_id = uuid.uuid4()
    row = _row(organization_id=org_id, verification_status=STATUS_PENDING)

    with patch.object(OrganizationEmailRepository, "get_for_org", return_value=row):
        with pytest.raises(ValueError, match="verification is pending"):
            OrganizationEmailService.send_test_email(
                db, org_id, "recipient@example.com"
            )


def test_send_test_email_requires_sender_email():
    db = MagicMock()
    with patch.object(OrganizationEmailRepository, "get_for_org", return_value=None):
        with pytest.raises(ValueError, match="not configured"):
            OrganizationEmailService.send_test_email(
                db, uuid.uuid4(), "recipient@example.com"
            )


def test_resolve_sender_returns_verified_identity():
    db = MagicMock()
    org_id = uuid.uuid4()
    row = _row(organization_id=org_id, verification_status=STATUS_VERIFIED)

    with patch.object(OrganizationEmailRepository, "get_for_org", return_value=row):
        sender = OrganizationEmailService.resolve_sender(db, org_id)

    assert sender.sender_name == "Nolimit Gaming"
    assert sender.sender_email == "info@nolimitgaming.bet"


def test_resolve_sender_rejects_missing_settings():
    db = MagicMock()
    with patch.object(OrganizationEmailRepository, "get_for_org", return_value=None):
        with pytest.raises(ValueError, match="not configured"):
            OrganizationEmailService.resolve_sender(db, uuid.uuid4())


def test_resolve_sender_rejects_failed_verification():
    db = MagicMock()
    row = _row(
        verification_status=STATUS_FAILED,
        verification_error="SES rejected",
    )
    with patch.object(OrganizationEmailRepository, "get_for_org", return_value=row):
        with pytest.raises(ValueError, match="verification failed"):
            OrganizationEmailService.resolve_sender(db, uuid.uuid4())


def test_send_customer_email_calls_org_mailer_with_threading():
    db = MagicMock()
    org_id = uuid.uuid4()
    row = _row(organization_id=org_id, verification_status=STATUS_VERIFIED)

    with (
        patch.object(OrganizationEmailRepository, "get_for_org", return_value=row),
        patch(
            "modules.organization_email.service.send_org_email",
            return_value={"message_id": "<test@example.com>"},
        ) as send_mock,
    ):
        result = OrganizationEmailService.send_customer_email(
            db,
            org_id,
            to="lead@example.com",
            subject="Hello",
            text_body="Body",
            in_reply_to="<parent@example.com>",
            references="<parent@example.com>",
        )

    assert result.message_id == "<test@example.com>"
    _, kwargs = send_mock.call_args
    assert kwargs["from_name"] == "Nolimit Gaming"
    assert kwargs["from_email"] == "info@nolimitgaming.bet"
    assert kwargs["in_reply_to"] == "<parent@example.com>"
    assert kwargs["references"] == "<parent@example.com>"


def test_send_test_email_calls_org_mailer():
    db = MagicMock()
    org_id = uuid.uuid4()
    row = _row(organization_id=org_id, verification_status=STATUS_VERIFIED)

    with (
        patch.object(OrganizationEmailRepository, "get_for_org", return_value=row),
        patch.object(
            OrganizationEmailService, "send_customer_email"
        ) as send_mock,
    ):
        send_mock.return_value = SentEmail(message_id="<test@example.com>")
        OrganizationEmailService.send_test_email(
            db, org_id, "Recipient@Example.com"
        )

    send_mock.assert_called_once()
    _, kwargs = send_mock.call_args
    assert kwargs["to"] == "recipient@example.com"


def test_send_test_email_surfaces_smtp_failure():
    db = MagicMock()
    org_id = uuid.uuid4()
    row = _row(organization_id=org_id, verification_status=STATUS_VERIFIED)

    with (
        patch.object(OrganizationEmailRepository, "get_for_org", return_value=row),
        patch.object(
            OrganizationEmailService,
            "send_customer_email",
            side_effect=RuntimeError("SMTP boom"),
        ),
    ):
        with pytest.raises(RuntimeError, match="Test email send failed"):
            OrganizationEmailService.send_test_email(
                db, org_id, "recipient@example.com"
            )


def test_send_transactional_email_returns_true_on_success():
    db = MagicMock()
    org_id = uuid.uuid4()

    with patch.object(
        OrganizationEmailService,
        "send_customer_email",
        return_value=SentEmail(message_id="<msg@example.com>"),
    ) as send_mock:
        ok = OrganizationEmailService.send_transactional_email(
            db,
            org_id,
            to="user@example.com",
            subject="Hello",
            text_body="Hi",
        )

    assert ok is True
    send_mock.assert_called_once()


def test_send_transactional_email_returns_false_when_sender_not_ready():
    db = MagicMock()
    org_id = uuid.uuid4()

    with patch.object(
        OrganizationEmailService,
        "send_customer_email",
        side_effect=ValueError("not verified"),
    ):
        ok = OrganizationEmailService.send_transactional_email(
            db,
            org_id,
            to="user@example.com",
            subject="Hello",
            text_body="Hi",
        )

    assert ok is False


def test_send_transactional_email_for_user_uses_verified_org():
    db = MagicMock()
    user_id = uuid.uuid4()
    org_id = uuid.uuid4()

    with (
        patch.object(
            OrganizationEmailService,
            "resolve_verified_org_id_for_user",
            return_value=org_id,
        ),
        patch.object(
            OrganizationEmailService,
            "send_transactional_email",
            return_value=True,
        ) as send_mock,
    ):
        ok = OrganizationEmailService.send_transactional_email_for_user(
            db,
            user_id,
            to="user@example.com",
            subject="Reset",
            text_body="Link",
        )

    assert ok is True
    send_mock.assert_called_once_with(
        db,
        org_id,
        to="user@example.com",
        subject="Reset",
        text_body="Link",
        html_body=None,
    )
