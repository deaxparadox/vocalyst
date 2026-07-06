"""Unit tests for the Microsoft 365 send OAuth start/callback endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from common.security.oauth_state import sign_oauth_state
from common.security.status import MembershipStatus
from modules.email_accounts.microsoft_router import (
    _msal_app,
    microsoft_email_oauth_callback,
    start_microsoft_email_oauth,
)


def test_msal_app_uses_common_authority_not_a_specific_tenant():
    """Regression test: a tenant-specific authority silently blocks every
    other organization's work/school accounts and all personal Microsoft
    accounts, since personal accounts have no home tenant to match against.
    The authority must always be "common", independent of any per-deployment
    tenant configuration."""
    app = _msal_app()
    assert app.authority.tenant == "common"


def _membership(status=MembershipStatus.ACTIVE):
    m = MagicMock()
    m.status = status
    return m


async def test_start_oauth_rejects_non_member():
    db = MagicMock()
    current_user = {"sub": str(uuid.uuid4())}

    with patch(
        "modules.email_accounts.microsoft_router.get_active_membership", return_value=None
    ):
        with pytest.raises(HTTPException) as exc:
            await start_microsoft_email_oauth(
                org_id=str(uuid.uuid4()), current_user=current_user, db=db
            )

    assert exc.value.status_code == 403


async def test_start_oauth_rejects_pending_member():
    """A membership row that exists but isn't ACTIVE (e.g. an unaccepted
    invite) must not be enough to connect a mailbox for that org."""
    db = MagicMock()
    current_user = {"sub": str(uuid.uuid4())}

    with patch(
        "modules.email_accounts.microsoft_router.get_active_membership",
        return_value=_membership(MembershipStatus.PENDING),
    ):
        with pytest.raises(HTTPException) as exc:
            await start_microsoft_email_oauth(
                org_id=str(uuid.uuid4()), current_user=current_user, db=db
            )

    assert exc.value.status_code == 403


async def test_start_oauth_signs_state_for_a_member():
    db = MagicMock()
    user_id = str(uuid.uuid4())
    org_id = str(uuid.uuid4())
    current_user = {"sub": user_id}

    fake_app = MagicMock()
    fake_app.get_authorization_request_url.return_value = (
        "https://login.microsoftonline.com/common/oauth2/v2.0/authorize?..."
    )

    with (
        patch(
            "modules.email_accounts.microsoft_router.get_active_membership",
            return_value=_membership(),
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
            "modules.email_accounts.microsoft_router._msal_app",
            return_value=fake_app,
        ),
    ):
        result = await start_microsoft_email_oauth(
            org_id=org_id, current_user=current_user, db=db
        )

    assert "auth_url" in result
    signed_state = fake_app.get_authorization_request_url.call_args.kwargs["state"]
    assert signed_state.count(".") == 2  # looks like a signed JWT


async def test_callback_redirects_gracefully_on_denied_consent():
    db = MagicMock()

    response = await microsoft_email_oauth_callback(
        code=None, state="", error="access_denied", db=db
    )

    assert response.status_code in (302, 307)
    assert "email_error" in response.headers["location"]


async def test_callback_redirects_gracefully_on_invalid_state():
    db = MagicMock()

    response = await microsoft_email_oauth_callback(
        code="some-code", state="not-a-real-signed-state", error=None, db=db
    )

    assert response.status_code in (302, 307)
    assert "email_error" in response.headers["location"]


async def test_callback_rejects_state_signed_for_a_different_provider():
    """A state minted for the Gmail flow must not be redeemable here."""
    db = MagicMock()
    gmail_state = sign_oauth_state(str(uuid.uuid4()), str(uuid.uuid4()), provider="gmail")

    response = await microsoft_email_oauth_callback(
        code="some-code", state=gmail_state, error=None, db=db
    )

    assert response.status_code in (302, 307)
    assert "email_error" in response.headers["location"]


async def test_callback_redirects_gracefully_when_caller_not_a_member():
    db = MagicMock()
    state = sign_oauth_state(str(uuid.uuid4()), str(uuid.uuid4()), provider="microsoft")

    with patch(
        "modules.email_accounts.microsoft_router.get_active_membership", return_value=None
    ):
        response = await microsoft_email_oauth_callback(
            code="some-code", state=state, error=None, db=db
        )

    assert response.status_code in (302, 307)
    assert "email_error" in response.headers["location"]


async def test_callback_redirects_gracefully_when_membership_pending():
    """Mirrors test_start_oauth_rejects_pending_member for the callback leg:
    a state can be validly signed for a real (user, org) pair while that
    user's membership is still PENDING — the callback must still refuse."""
    db = MagicMock()
    state = sign_oauth_state(str(uuid.uuid4()), str(uuid.uuid4()), provider="microsoft")

    with patch(
        "modules.email_accounts.microsoft_router.get_active_membership",
        return_value=_membership(MembershipStatus.PENDING),
    ):
        response = await microsoft_email_oauth_callback(
            code="some-code", state=state, error=None, db=db
        )

    assert response.status_code in (302, 307)
    assert "email_error" in response.headers["location"]


async def test_callback_redirects_gracefully_when_refresh_token_missing():
    """Microsoft can omit refresh_token from the code exchange (e.g. under
    certain tenant Conditional Access policies) — persisting an empty one
    would silently break the connection an hour later; must fail now."""
    db = MagicMock()
    org_id = uuid.uuid4()
    state = sign_oauth_state(str(uuid.uuid4()), str(org_id), provider="microsoft")

    fake_app = MagicMock()
    fake_app.acquire_token_by_authorization_code.return_value = {
        "access_token": "access-tok",
        "expires_in": 3600,
        # no refresh_token key at all
    }

    with (
        patch(
            "modules.email_accounts.microsoft_router.get_active_membership",
            return_value=_membership(),
        ),
        patch("modules.email_accounts.microsoft_router._msal_app", return_value=fake_app),
        patch(
            "modules.email_accounts.microsoft_router.EmailAccountService.upsert_from_oauth"
        ) as mock_upsert,
    ):
        response = await microsoft_email_oauth_callback(
            code="some-code", state=state, error=None, db=db
        )

    assert response.status_code in (302, 307)
    assert "email_error" in response.headers["location"]
    mock_upsert.assert_not_called()


async def test_callback_redirects_gracefully_when_token_exchange_rejected():
    db = MagicMock()
    org_id = uuid.uuid4()
    state = sign_oauth_state(str(uuid.uuid4()), str(org_id), provider="microsoft")

    fake_app = MagicMock()
    fake_app.acquire_token_by_authorization_code.return_value = {
        "error": "invalid_grant",
        "error_description": "code already redeemed",
    }

    with (
        patch(
            "modules.email_accounts.microsoft_router.get_active_membership",
            return_value=_membership(),
        ),
        patch("modules.email_accounts.microsoft_router._msal_app", return_value=fake_app),
    ):
        response = await microsoft_email_oauth_callback(
            code="some-code", state=state, error=None, db=db
        )

    assert response.status_code in (302, 307)
    assert "email_error" in response.headers["location"]


async def test_callback_redirects_gracefully_when_persist_fails():
    db = MagicMock()
    org_id = uuid.uuid4()
    state = sign_oauth_state(str(uuid.uuid4()), str(org_id), provider="microsoft")

    fake_app = MagicMock()
    fake_app.acquire_token_by_authorization_code.return_value = {
        "access_token": "access-tok",
        "refresh_token": "refresh-tok",
        "expires_in": 3600,
    }

    fake_me_response = MagicMock()
    fake_me_response.status_code = 200
    fake_me_response.json.return_value = {
        "mail": "user@contoso.com",
        "displayName": "User Name",
    }

    with (
        patch(
            "modules.email_accounts.microsoft_router.get_active_membership",
            return_value=_membership(),
        ),
        patch(
            "modules.email_accounts.router.EmailRoutingService.get_mode",
            return_value="mailbox",
        ),
        patch(
            "modules.email_accounts.router.EmailAccountService.get_active_account",
            return_value=None,
        ),
        patch("modules.email_accounts.microsoft_router._msal_app", return_value=fake_app),
        patch("requests.get", return_value=fake_me_response),
        patch(
            "modules.email_accounts.microsoft_router.EmailAccountService.upsert_from_oauth",
            side_effect=RuntimeError("db unavailable"),
        ),
    ):
        response = await microsoft_email_oauth_callback(
            code="some-code", state=state, error=None, db=db
        )

    assert response.status_code in (302, 307)
    assert "email_error" in response.headers["location"]


async def test_callback_persists_account_on_success():
    db = MagicMock()
    org_id = uuid.uuid4()
    state = sign_oauth_state(str(uuid.uuid4()), str(org_id), provider="microsoft")

    fake_app = MagicMock()
    fake_app.acquire_token_by_authorization_code.return_value = {
        "access_token": "access-tok",
        "refresh_token": "refresh-tok",
        "expires_in": 3600,
    }

    fake_me_response = MagicMock()
    fake_me_response.status_code = 200
    fake_me_response.json.return_value = {
        "mail": "user@contoso.com",
        "displayName": "User Name",
    }

    with (
        patch(
            "modules.email_accounts.microsoft_router.get_active_membership",
            return_value=_membership(),
        ),
        patch(
            "modules.email_accounts.router.EmailRoutingService.get_mode",
            return_value="mailbox",
        ),
        patch(
            "modules.email_accounts.router.EmailAccountService.get_active_account",
            return_value=None,
        ),
        patch("modules.email_accounts.microsoft_router._msal_app", return_value=fake_app),
        patch("requests.get", return_value=fake_me_response),
        patch(
            "modules.email_accounts.microsoft_router.EmailAccountService.upsert_from_oauth"
        ) as mock_upsert,
    ):
        response = await microsoft_email_oauth_callback(
            code="some-code", state=state, error=None, db=db
        )

    assert response.status_code in (302, 307)
    assert "email_connected=microsoft" in response.headers["location"]
    mock_upsert.assert_called_once()
    kwargs = mock_upsert.call_args.kwargs
    assert kwargs["provider"] == "microsoft"
    assert kwargs["email"] == "user@contoso.com"
    assert kwargs["access_token"] == "access-tok"


async def test_start_oauth_blocked_when_mode_is_ses():
    db = MagicMock()
    current_user = {"sub": str(uuid.uuid4())}

    with (
        patch(
            "modules.email_accounts.microsoft_router.get_active_membership",
            return_value=_membership(),
        ),
        patch(
            "modules.email_accounts.router.EmailRoutingService.get_mode",
            return_value="ses",
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            await start_microsoft_email_oauth(
                org_id=str(uuid.uuid4()), current_user=current_user, db=db
            )

    assert exc.value.status_code == 400
    assert "customer mailbox" in exc.value.detail.lower()


async def test_callback_rejects_second_mailbox_when_gmail_already_active():
    """A Gmail mailbox already active for the org blocks a Microsoft connect
    too — the invariant is one mailbox org-wide, not one per provider."""
    db = MagicMock()
    org_id = uuid.uuid4()
    state = sign_oauth_state(str(uuid.uuid4()), str(org_id), provider="microsoft")

    fake_app = MagicMock()
    fake_app.acquire_token_by_authorization_code.return_value = {
        "access_token": "access-tok",
        "refresh_token": "refresh-tok",
        "expires_in": 3600,
    }

    fake_me_response = MagicMock()
    fake_me_response.status_code = 200
    fake_me_response.json.return_value = {
        "mail": "user@contoso.com",
        "displayName": "User Name",
    }

    with (
        patch(
            "modules.email_accounts.microsoft_router.get_active_membership",
            return_value=_membership(),
        ),
        patch(
            "modules.email_accounts.router.EmailRoutingService.get_mode",
            return_value="mailbox",
        ),
        patch(
            "modules.email_accounts.router.EmailAccountService.get_active_account",
            return_value=MagicMock(provider="gmail", email="existing@acme.com"),
        ),
        patch("modules.email_accounts.microsoft_router._msal_app", return_value=fake_app),
        patch("requests.get", return_value=fake_me_response),
        patch(
            "modules.email_accounts.microsoft_router.EmailAccountService.upsert_from_oauth"
        ) as mock_upsert,
    ):
        response = await microsoft_email_oauth_callback(
            code="some-code", state=state, error=None, db=db
        )

    assert response.status_code in (302, 307)
    assert "email_error" in response.headers["location"]
    mock_upsert.assert_not_called()
