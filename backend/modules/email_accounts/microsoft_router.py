"""Microsoft 365 (Graph) OAuth endpoints for connecting a send mailbox.

Mounted at ``/auth/microsoft/email`` (outside /api/v1), mirroring the Gmail
send OAuth flow in :mod:`modules.email_accounts.router`. The provider-agnostic
CRUD endpoints (list/delete/test) already live there and are reused as-is —
this module only adds the Microsoft-specific authorization/callback routes.

Routes
------
GET  /auth/microsoft/email              → Microsoft OAuth authorization URL
GET  /auth/microsoft/email/callback     → exchange code, persist account
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from common.logging import get_logger
from common.security.dependencies import get_current_user
from common.security.oauth_state import sign_oauth_state, verify_oauth_state
from common.security.status import MembershipStatus
from config.settings import settings
from database.dependencies import get_db
from modules.auth.tenant import get_active_membership
from modules.email_accounts.router import (
    _assert_mailbox_connect_allowed,
    _frontend_settings_url,
)
from modules.email_accounts.service import EmailAccountService

log = get_logger("email_accounts.microsoft_router")

auth_router = APIRouter(tags=["Email Auth"])

_GRAPH_SCOPES = [
    "https://graph.microsoft.com/Mail.Send",
    "https://graph.microsoft.com/User.Read",
]
_GRAPH_ME_URL = "https://graph.microsoft.com/v1.0/me"

# "common" is required — not a specific tenant ID — so both work/school
# (any Azure AD tenant) and personal Microsoft accounts can authenticate.
# A tenant-specific authority scopes sign-in to that one directory only,
# which silently locks out every other organization's users and all
# personal accounts (which have no home tenant to match against).
_MICROSOFT_AUTHORITY = "https://login.microsoftonline.com/common"


def _msal_app():
    import msal

    return msal.ConfidentialClientApplication(
        client_id=settings.MICROSOFT_CLIENT_ID,
        client_credential=settings.MICROSOFT_CLIENT_SECRET,
        authority=_MICROSOFT_AUTHORITY,
    )


@auth_router.get("", summary="Start Microsoft 365 send OAuth flow")
async def start_microsoft_email_oauth(
    org_id: str = Query(..., description="Organization ID to connect for"),
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        org_uuid = uuid.UUID(org_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid org_id")

    membership = get_active_membership(db, current_user["sub"], org_uuid)
    if membership is None or membership.status != MembershipStatus.ACTIVE:
        raise HTTPException(
            status_code=403, detail="You are not an active member of this organization"
        )

    try:
        _assert_mailbox_connect_allowed(db, org_uuid)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    state = sign_oauth_state(current_user["sub"], org_id, provider="microsoft")

    auth_url = _msal_app().get_authorization_request_url(
        _GRAPH_SCOPES,
        state=state,
        redirect_uri=settings.MICROSOFT_EMAIL_REDIRECT_URI,
        prompt="select_account",
    )

    return {"auth_url": auth_url}


@auth_router.get(
    "/callback", summary="Microsoft email OAuth callback", include_in_schema=False
)
async def microsoft_email_oauth_callback(
    code: Optional[str] = Query(None),
    state: str = Query(""),
    error: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    if error or not code:
        log.info("email_accounts.microsoft.oauth_callback.denied_or_missing_code", error=error)
        return RedirectResponse(url=_frontend_settings_url(success=False, provider="microsoft"))

    try:
        user_id, org_id_str = verify_oauth_state(state, provider="microsoft")
    except ValueError as exc:
        log.warning("email_accounts.microsoft.oauth_callback.invalid_state", error=str(exc))
        return RedirectResponse(url=_frontend_settings_url(success=False, provider="microsoft"))

    try:
        org_id = uuid.UUID(org_id_str)
    except ValueError:
        return RedirectResponse(url=_frontend_settings_url(success=False, provider="microsoft"))

    membership = get_active_membership(db, user_id, org_id)
    if membership is None or membership.status != MembershipStatus.ACTIVE:
        log.warning(
            "email_accounts.microsoft.oauth_callback.membership_not_found",
            user_id=user_id,
            org_id=str(org_id),
        )
        return RedirectResponse(url=_frontend_settings_url(success=False, provider="microsoft"))

    try:
        result = _msal_app().acquire_token_by_authorization_code(
            code,
            scopes=_GRAPH_SCOPES,
            redirect_uri=settings.MICROSOFT_EMAIL_REDIRECT_URI,
        )
    except Exception as exc:
        log.warning("email_accounts.microsoft.oauth_callback.token_fetch_failed", error=str(exc))
        return RedirectResponse(url=_frontend_settings_url(success=False, provider="microsoft"))

    if "access_token" not in result:
        log.warning(
            "email_accounts.microsoft.oauth_callback.token_fetch_rejected",
            error=result.get("error"),
            error_description=result.get("error_description"),
        )
        return RedirectResponse(url=_frontend_settings_url(success=False, provider="microsoft"))

    access_token = result["access_token"]
    refresh_token = result.get("refresh_token", "")
    if not refresh_token:
        # Without a refresh token the connection silently breaks the moment
        # the short-lived access token expires (~1 hour) — fail the connect
        # attempt now instead of persisting a mailbox that can't be renewed.
        log.warning(
            "email_accounts.microsoft.oauth_callback.missing_refresh_token",
            org_id=str(org_id),
        )
        return RedirectResponse(url=_frontend_settings_url(success=False, provider="microsoft"))
    expiry = datetime.utcnow() + timedelta(seconds=result.get("expires_in", 3600))

    mailbox_email: Optional[str] = None
    display_name: Optional[str] = None
    try:
        import requests as http_requests

        resp = http_requests.get(
            _GRAPH_ME_URL,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=5,
        )
        if resp.status_code == 200:
            data = resp.json()
            mailbox_email = data.get("mail") or data.get("userPrincipalName")
            display_name = data.get("displayName")
    except Exception:
        pass

    if not mailbox_email:
        return RedirectResponse(url=_frontend_settings_url(success=False, provider="microsoft"))

    try:
        _assert_mailbox_connect_allowed(
            db, org_id, target_provider="microsoft", target_email=mailbox_email
        )
    except ValueError as exc:
        log.warning(
            "email_accounts.microsoft.oauth_callback.mode_gate_rejected",
            org_id=str(org_id),
            error=str(exc),
        )
        return RedirectResponse(url=_frontend_settings_url(success=False, provider="microsoft"))

    try:
        EmailAccountService.upsert_from_oauth(
            db,
            org_id=org_id,
            provider="microsoft",
            email=mailbox_email,
            access_token=access_token,
            refresh_token=refresh_token,
            token_expiry=expiry,
            display_name=display_name,
        )
    except Exception as exc:
        log.error(
            "email_accounts.microsoft.oauth_callback.persist_failed",
            org_id=str(org_id),
            error=str(exc),
        )
        return RedirectResponse(url=_frontend_settings_url(success=False, provider="microsoft"))

    log.info(
        "email_accounts.microsoft.oauth_connected",
        org_id=str(org_id),
        email=mailbox_email,
    )
    return RedirectResponse(url=_frontend_settings_url(success=True, provider="microsoft"))
