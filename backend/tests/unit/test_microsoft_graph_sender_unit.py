"""Unit tests for MicrosoftGraphSender (delegated Mail.Send via Graph)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from cryptography.fernet import Fernet

from modules.calendar.encryption import encrypt_token
from modules.email_accounts.model import EmailAccount
from modules.email_accounts.providers.microsoft import MicrosoftGraphSender


@pytest.fixture(autouse=True)
def _token_key(monkeypatch):
    monkeypatch.setattr(
        "modules.calendar.encryption.settings.TOKEN_ENCRYPTION_KEY",
        Fernet.generate_key().decode(),
    )


def _account(*, access_token="access-tok", refresh_token="refresh-tok", expiry=None) -> EmailAccount:
    return EmailAccount(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        provider="microsoft",
        email="user@contoso.com",
        display_name="User Name",
        access_token_enc=encrypt_token(access_token),
        refresh_token_enc=encrypt_token(refresh_token),
        token_expiry=expiry,
        is_active=True,
    )


def test_send_email_posts_expected_graph_payload():
    account = _account(expiry=datetime.utcnow() + timedelta(hours=1))
    sender = MicrosoftGraphSender(account)

    fake_resp = MagicMock(status_code=202)
    fake_resp.raise_for_status.return_value = None

    with patch("modules.email_accounts.providers.microsoft.requests.post", return_value=fake_resp) as mock_post:
        result = sender.send_email(to="lead@example.com", subject="Hi", text_body="Hello there")

    assert result.message_id
    url, kwargs = mock_post.call_args[0][0], mock_post.call_args[1]
    assert url == "https://graph.microsoft.com/v1.0/me/sendMail"
    assert kwargs["headers"]["Authorization"] == "Bearer access-tok"
    payload = kwargs["json"]
    assert payload["message"]["subject"] == "Hi"
    assert payload["message"]["body"] == {"contentType": "Text", "content": "Hello there"}
    assert payload["message"]["toRecipients"] == [{"emailAddress": {"address": "lead@example.com"}}]


def test_send_email_uses_html_content_type_when_html_body_given():
    account = _account(expiry=datetime.utcnow() + timedelta(hours=1))
    sender = MicrosoftGraphSender(account)

    fake_resp = MagicMock(status_code=202)
    fake_resp.raise_for_status.return_value = None

    with patch("modules.email_accounts.providers.microsoft.requests.post", return_value=fake_resp) as mock_post:
        sender.send_email(
            to="lead@example.com", subject="Hi", text_body="plain", html_body="<p>rich</p>"
        )

    payload = mock_post.call_args[1]["json"]
    assert payload["message"]["body"] == {"contentType": "HTML", "content": "<p>rich</p>"}


def test_send_email_retries_once_on_429_then_succeeds():
    """A single transient throttle response must not surface as a send
    failure — send_via_sender marks the account inactive on any exception,
    so a bare 429 would wrongly disconnect a perfectly healthy mailbox."""
    account = _account(expiry=datetime.utcnow() + timedelta(hours=1))
    sender = MicrosoftGraphSender(account)

    throttled = MagicMock(status_code=429, headers={"Retry-After": "0"})
    ok = MagicMock(status_code=202, headers={})
    ok.raise_for_status.return_value = None

    with (
        patch(
            "modules.email_accounts.providers.microsoft.requests.post",
            side_effect=[throttled, ok],
        ) as mock_post,
        patch("modules.email_accounts.providers.microsoft.time.sleep") as mock_sleep,
    ):
        result = sender.send_email(to="lead@example.com", subject="Hi", text_body="Hello")

    assert result.message_id
    assert mock_post.call_count == 2
    mock_sleep.assert_called_once()


def test_send_email_raises_after_exhausting_throttle_retries():
    account = _account(expiry=datetime.utcnow() + timedelta(hours=1))
    sender = MicrosoftGraphSender(account)

    throttled = MagicMock(status_code=429, headers={"Retry-After": "0"})
    throttled.raise_for_status.side_effect = RuntimeError("429 Too Many Requests")

    with (
        patch(
            "modules.email_accounts.providers.microsoft.requests.post",
            return_value=throttled,
        ) as mock_post,
        patch("modules.email_accounts.providers.microsoft.time.sleep"),
    ):
        with pytest.raises(RuntimeError):
            sender.send_email(to="lead@example.com", subject="Hi", text_body="Hello")

    assert mock_post.call_count == 2  # initial attempt + one retry, then give up


def test_send_email_raises_on_graph_http_error():
    account = _account(expiry=datetime.utcnow() + timedelta(hours=1))
    sender = MicrosoftGraphSender(account)

    fake_resp = MagicMock(status_code=403)
    fake_resp.raise_for_status.side_effect = RuntimeError("403 Forbidden")

    with patch("modules.email_accounts.providers.microsoft.requests.post", return_value=fake_resp):
        with pytest.raises(RuntimeError):
            sender.send_email(to="lead@example.com", subject="Hi", text_body="Hello")


def test_valid_unexpired_token_is_not_refreshed():
    account = _account(expiry=datetime.utcnow() + timedelta(hours=1))
    sender = MicrosoftGraphSender(account)

    with patch("msal.ConfidentialClientApplication") as mock_msal:
        token = sender._get_valid_access_token()

    assert token == "access-tok"
    mock_msal.assert_not_called()


def test_token_refresh_uses_common_authority_not_a_specific_tenant():
    """Regression test: the refresh-token exchange must use the same
    tenant-agnostic "common" authority as the initial connect flow, or a
    work/school account from a different tenant (or a personal account)
    would authenticate fine once and then fail on the very first refresh."""
    account = _account(expiry=datetime.utcnow() - timedelta(minutes=1))
    fake_app = MagicMock()
    fake_app.acquire_token_by_refresh_token.return_value = {
        "access_token": "new-access-tok",
        "expires_in": 3600,
    }

    with patch("msal.ConfidentialClientApplication", return_value=fake_app) as mock_msal:
        MicrosoftGraphSender(account)._get_valid_access_token()

    assert mock_msal.call_args.kwargs["authority"] == "https://login.microsoftonline.com/common"


def test_expiring_token_is_refreshed_and_persisted():
    account = _account(expiry=datetime.utcnow() + timedelta(minutes=1))
    db = MagicMock()
    sender = MicrosoftGraphSender(account, db=db)

    fake_app = MagicMock()
    fake_app.acquire_token_by_refresh_token.return_value = {
        "access_token": "new-access-tok",
        "refresh_token": "new-refresh-tok",
        "expires_in": 3600,
    }

    with patch("msal.ConfidentialClientApplication", return_value=fake_app):
        token = sender._get_valid_access_token()

    assert token == "new-access-tok"
    from modules.calendar.encryption import decrypt_token

    assert decrypt_token(account.access_token_enc) == "new-access-tok"
    assert decrypt_token(account.refresh_token_enc) == "new-refresh-tok"
    db.commit.assert_called_once()


def test_missing_expiry_triggers_refresh():
    account = _account(expiry=None)
    fake_app = MagicMock()
    fake_app.acquire_token_by_refresh_token.return_value = {
        "access_token": "new-access-tok",
        "expires_in": 3600,
    }

    with patch("msal.ConfidentialClientApplication", return_value=fake_app):
        token = MicrosoftGraphSender(account)._get_valid_access_token()

    assert token == "new-access-tok"


def test_token_refresh_failure_raises_runtime_error():
    account = _account(expiry=datetime.utcnow() - timedelta(minutes=1))
    fake_app = MagicMock()
    fake_app.acquire_token_by_refresh_token.return_value = {
        "error": "invalid_grant",
        "error_description": "refresh token expired",
    }

    with patch("msal.ConfidentialClientApplication", return_value=fake_app):
        with pytest.raises(RuntimeError, match="invalid_grant"):
            MicrosoftGraphSender(account)._get_valid_access_token()
