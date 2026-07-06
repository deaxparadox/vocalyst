"""Unit tests for the Gmail-send OAuth start/callback endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from common.security.oauth_state import sign_oauth_state
from modules.email_accounts.router import (
    gmail_email_oauth_callback,
    start_gmail_email_oauth,
)


async def test_start_oauth_rejects_non_member():
    db = MagicMock()
    current_user = {"sub": str(uuid.uuid4())}

    with patch(
        "modules.email_accounts.router.get_active_membership", return_value=None
    ):
        with pytest.raises(HTTPException) as exc:
            await start_gmail_email_oauth(
                org_id=str(uuid.uuid4()), current_user=current_user, db=db
            )

    assert exc.value.status_code == 403


async def test_start_oauth_signs_state_for_a_member():
    db = MagicMock()
    user_id = str(uuid.uuid4())
    org_id = str(uuid.uuid4())
    current_user = {"sub": user_id}

    fake_flow = MagicMock()
    fake_flow.authorization_url.return_value = (
        "https://accounts.google.com/o/oauth2/auth?...",
        None,
    )
    fake_flow.code_verifier = None

    with (
        patch(
            "modules.email_accounts.router.get_active_membership",
            return_value=MagicMock(),
        ),
        patch(
            "modules.email_accounts.router.EmailRoutingService.get_mode",
            return_value="mailbox",
        ),
        patch(
            "modules.email_accounts.router.EmailAccountService.get_active_account",
            return_value=None,
        ),
        patch(
            "google_auth_oauthlib.flow.Flow.from_client_config",
            return_value=fake_flow,
        ),
    ):
        result = await start_gmail_email_oauth(
            org_id=org_id, current_user=current_user, db=db
        )

    assert "auth_url" in result
    signed_state = fake_flow.authorization_url.call_args.kwargs["state"]
    assert signed_state.count(".") == 2  # looks like a signed JWT, not "user:org"


async def test_callback_redirects_gracefully_on_denied_consent():
    db = MagicMock()

    response = await gmail_email_oauth_callback(
        code=None, state="", error="access_denied", db=db
    )

    assert response.status_code in (302, 307)
    assert "email_error" in response.headers["location"]


async def test_callback_redirects_gracefully_on_invalid_state():
    db = MagicMock()

    response = await gmail_email_oauth_callback(
        code="some-code", state="not-a-real-signed-state", error=None, db=db
    )

    assert response.status_code in (302, 307)
    assert "email_error" in response.headers["location"]


async def test_callback_redirects_gracefully_when_caller_not_a_member():
    db = MagicMock()
    state = sign_oauth_state(str(uuid.uuid4()), str(uuid.uuid4()))

    with patch(
        "modules.email_accounts.router.get_active_membership", return_value=None
    ):
        response = await gmail_email_oauth_callback(
            code="some-code", state=state, error=None, db=db
        )

    assert response.status_code in (302, 307)
    assert "email_error" in response.headers["location"]


async def test_callback_redirects_gracefully_when_persist_fails():
    """This is the exact bug an invalid TOKEN_ENCRYPTION_KEY used to cause:
    a persist failure inside upsert_from_oauth must redirect, not 500."""
    db = MagicMock()
    org_id = uuid.uuid4()
    state = sign_oauth_state(str(uuid.uuid4()), str(org_id))

    fake_creds = MagicMock()
    fake_creds.token = "access-token"
    fake_creds.refresh_token = "refresh-token"
    fake_creds.expiry = datetime.now(timezone.utc)

    fake_flow = MagicMock()
    fake_flow.credentials = fake_creds

    fake_userinfo_response = MagicMock()
    fake_userinfo_response.status_code = 200
    fake_userinfo_response.json.return_value = {
        "email": "user@example.com",
        "name": "User",
    }

    with (
        patch(
            "modules.email_accounts.router.get_active_membership",
            return_value=MagicMock(),
        ),
        patch(
            "modules.email_accounts.router.EmailRoutingService.get_mode",
            return_value="mailbox",
        ),
        patch(
            "modules.email_accounts.router.EmailAccountService.get_active_account",
            return_value=None,
        ),
        patch(
            "google_auth_oauthlib.flow.Flow.from_client_config",
            return_value=fake_flow,
        ),
        patch("requests.get", return_value=fake_userinfo_response),
        patch(
            "modules.email_accounts.router.EmailAccountService.upsert_from_oauth",
            side_effect=RuntimeError("TOKEN_ENCRYPTION_KEY is not a valid Fernet key"),
        ),
    ):
        response = await gmail_email_oauth_callback(
            code="some-code", state=state, error=None, db=db
        )

    assert response.status_code in (302, 307)
    assert "email_error" in response.headers["location"]


async def test_start_oauth_blocked_when_mode_is_ses():
    db = MagicMock()
    current_user = {"sub": str(uuid.uuid4())}

    with (
        patch(
            "modules.email_accounts.router.get_active_membership",
            return_value=MagicMock(),
        ),
        patch(
            "modules.email_accounts.router.EmailRoutingService.get_mode",
            return_value="ses",
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            await start_gmail_email_oauth(
                org_id=str(uuid.uuid4()), current_user=current_user, db=db
            )

    assert exc.value.status_code == 400
    assert "customer mailbox" in exc.value.detail.lower()


async def test_start_oauth_blocked_when_mailbox_already_active():
    db = MagicMock()
    current_user = {"sub": str(uuid.uuid4())}

    with (
        patch(
            "modules.email_accounts.router.get_active_membership",
            return_value=MagicMock(),
        ),
        patch(
            "modules.email_accounts.router.EmailRoutingService.get_mode",
            return_value="mailbox",
        ),
        patch(
            "modules.email_accounts.router.EmailAccountService.get_active_account",
            return_value=MagicMock(provider="gmail", email="existing@acme.com"),
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            await start_gmail_email_oauth(
                org_id=str(uuid.uuid4()), current_user=current_user, db=db
            )

    assert exc.value.status_code == 400
    assert "already connected" in exc.value.detail.lower()


async def test_callback_rejects_second_mailbox_when_one_already_active():
    db = MagicMock()
    org_id = uuid.uuid4()
    state = sign_oauth_state(str(uuid.uuid4()), str(org_id))

    fake_creds = MagicMock()
    fake_creds.token = "access-token"
    fake_creds.refresh_token = "refresh-token"
    fake_creds.expiry = datetime.now(timezone.utc)

    fake_flow = MagicMock()
    fake_flow.credentials = fake_creds

    fake_userinfo_response = MagicMock()
    fake_userinfo_response.status_code = 200
    fake_userinfo_response.json.return_value = {
        "email": "new-mailbox@example.com",
        "name": "New",
    }

    with (
        patch(
            "modules.email_accounts.router.get_active_membership",
            return_value=MagicMock(),
        ),
        patch(
            "google_auth_oauthlib.flow.Flow.from_client_config",
            return_value=fake_flow,
        ),
        patch("requests.get", return_value=fake_userinfo_response),
        patch(
            "modules.email_accounts.router.EmailRoutingService.get_mode",
            return_value="mailbox",
        ),
        patch(
            "modules.email_accounts.router.EmailAccountService.get_active_account",
            return_value=MagicMock(provider="gmail", email="existing@acme.com"),
        ),
        patch(
            "modules.email_accounts.router.EmailAccountService.upsert_from_oauth"
        ) as upsert_mock,
    ):
        response = await gmail_email_oauth_callback(
            code="some-code", state=state, error=None, db=db
        )

    assert response.status_code in (302, 307)
    assert "email_error" in response.headers["location"]
    upsert_mock.assert_not_called()


async def test_callback_allows_reconnecting_the_currently_active_mailbox():
    db = MagicMock()
    org_id = uuid.uuid4()
    state = sign_oauth_state(str(uuid.uuid4()), str(org_id))

    fake_creds = MagicMock()
    fake_creds.token = "access-token"
    fake_creds.refresh_token = "refresh-token"
    fake_creds.expiry = datetime.now(timezone.utc)

    fake_flow = MagicMock()
    fake_flow.credentials = fake_creds

    fake_userinfo_response = MagicMock()
    fake_userinfo_response.status_code = 200
    fake_userinfo_response.json.return_value = {
        "email": "same@acme.com",
        "name": "Same",
    }

    with (
        patch(
            "modules.email_accounts.router.get_active_membership",
            return_value=MagicMock(),
        ),
        patch(
            "google_auth_oauthlib.flow.Flow.from_client_config",
            return_value=fake_flow,
        ),
        patch("requests.get", return_value=fake_userinfo_response),
        patch(
            "modules.email_accounts.router.EmailRoutingService.get_mode",
            return_value="mailbox",
        ),
        patch(
            "modules.email_accounts.router.EmailAccountService.get_active_account",
            return_value=MagicMock(provider="gmail", email="same@acme.com"),
        ),
        patch(
            "modules.email_accounts.router.EmailAccountService.upsert_from_oauth"
        ) as upsert_mock,
    ):
        response = await gmail_email_oauth_callback(
            code="some-code", state=state, error=None, db=db
        )

    assert response.status_code in (302, 307)
    assert "email_connected" in response.headers["location"]
    upsert_mock.assert_called_once()
