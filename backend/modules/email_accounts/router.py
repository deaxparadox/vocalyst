"""Gmail OAuth + email account management endpoints.

Mounted at ``/auth/google/email`` (outside /api/v1) for the Gmail send redirect.

Routes
------
GET  /auth/google/email              → Gmail OAuth authorization URL
GET  /auth/google/email/callback     → exchange code, persist account
GET  /api/v1/email-accounts          → list connected mailboxes
DELETE /api/v1/email-accounts/{id}   → revoke + delete
POST /api/v1/email-accounts/{id}/test → send test email
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from common.logging import get_logger
from common.security.dependencies import get_current_user
from common.security.authorization import requires
from common.security.oauth_state import sign_oauth_state, verify_oauth_state
from common.security.roles import Role
from config.settings import settings
from database.dependencies import get_db
from modules.auth.repository import AuthRepository
from modules.auth.tenant import get_active_membership, get_current_tenant
from modules.email_accounts.schema import EmailAccountOut
from modules.email_accounts.service import EmailAccountService
from modules.email_routing.service import EmailRoutingService

log = get_logger("email_accounts.router")

auth_router = APIRouter(tags=["Email Auth"])
api_router = APIRouter(prefix="/email-accounts", tags=["Email Accounts"])

_GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/userinfo.email",
    "openid",
]


def _google_client_config() -> dict:
    return {
        "web": {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [settings.GOOGLE_EMAIL_REDIRECT_URI],
        }
    }


def _assert_mailbox_connect_allowed(
    db: Session,
    org_id: uuid.UUID,
    *,
    target_provider: str | None = None,
    target_email: str | None = None,
) -> None:
    """Raise ``ValueError`` unless a new mailbox connection is allowed.

    Called at OAuth start (target mailbox not known yet — coarse, fail-fast
    check) and again at the callback (target known — authoritative, handles
    races such as two tabs or a mode switch mid-flow). Reconnecting the
    org's currently-active mailbox (token refresh) is always allowed.
    """
    mode = EmailRoutingService.get_mode(db, org_id)
    if mode != EmailRoutingService.MODE_MAILBOX:
        raise ValueError(
            "Mailbox connections require Customer Mailbox as the "
            "organization's email sending mode. Choose it in "
            "Settings → Integrations first."
        )

    existing = EmailAccountService.get_active_account(db, org_id)
    if existing is None:
        return
    if (
        target_provider is not None
        and target_email is not None
        and existing.provider == target_provider
        and existing.email == target_email
    ):
        return  # reconnecting the currently-active mailbox

    raise ValueError(
        "A mailbox is already connected for this organization. Remove it "
        "in Settings before connecting a different one."
    )


def _frontend_settings_url(*, success: bool = True, provider: str = "gmail") -> str:
    base = settings.APP_LOGIN_URL.replace("/login", "")
    if success:
        return f"{base}/settings?email_connected={provider}"
    return f"{base}/settings?email_error=1"


@auth_router.get("", summary="Start Gmail send OAuth flow")
async def start_gmail_email_oauth(
    org_id: str = Query(..., description="Organization ID to connect for"),
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from google_auth_oauthlib.flow import Flow
    import redis as _redis

    try:
        org_uuid = uuid.UUID(org_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid org_id")

    if get_active_membership(db, current_user["sub"], org_uuid) is None:
        raise HTTPException(
            status_code=403, detail="You are not a member of this organization"
        )

    try:
        _assert_mailbox_connect_allowed(db, org_uuid)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    state = sign_oauth_state(current_user["sub"], org_id)

    flow = Flow.from_client_config(
        _google_client_config(),
        scopes=_GMAIL_SCOPES,
    )
    flow.redirect_uri = settings.GOOGLE_EMAIL_REDIRECT_URI

    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
        state=state,
    )

    code_verifier = getattr(flow, "code_verifier", None)
    if code_verifier:
        try:
            r = _redis.from_url(settings.REDIS_URL, decode_responses=True)
            r.setex(f"oauth:email:cv:{state}", 300, code_verifier)
        except Exception as exc:
            log.warning("email_accounts.oauth.store_verifier_failed", error=str(exc))

    return {"auth_url": auth_url}


@auth_router.get("/callback", summary="Gmail email OAuth callback", include_in_schema=False)
async def gmail_email_oauth_callback(
    code: Optional[str] = Query(None),
    state: str = Query(""),
    error: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    if error or not code:
        log.info("email_accounts.oauth_callback.denied_or_missing_code", error=error)
        return RedirectResponse(url=_frontend_settings_url(success=False))

    try:
        user_id, org_id_str = verify_oauth_state(state)
    except ValueError as exc:
        log.warning("email_accounts.oauth_callback.invalid_state", error=str(exc))
        return RedirectResponse(url=_frontend_settings_url(success=False))

    try:
        org_id = uuid.UUID(org_id_str)
    except ValueError:
        return RedirectResponse(url=_frontend_settings_url(success=False))

    if get_active_membership(db, user_id, org_id) is None:
        log.warning(
            "email_accounts.oauth_callback.membership_not_found",
            user_id=user_id,
            org_id=str(org_id),
        )
        return RedirectResponse(url=_frontend_settings_url(success=False))

    from google_auth_oauthlib.flow import Flow
    import requests as http_requests

    flow = Flow.from_client_config(
        _google_client_config(),
        scopes=_GMAIL_SCOPES,
        state=state,
    )
    flow.redirect_uri = settings.GOOGLE_EMAIL_REDIRECT_URI

    code_verifier: Optional[str] = None
    try:
        import redis as _redis

        r = _redis.from_url(settings.REDIS_URL, decode_responses=True)
        code_verifier = r.get(f"oauth:email:cv:{state}")
        if code_verifier:
            r.delete(f"oauth:email:cv:{state}")
    except Exception:
        pass

    try:
        # Calendar and Gmail share one Google OAuth client (see
        # _google_client_config). If this Google account already granted
        # Calendar's scopes in an earlier consent, Google returns the union
        # of every scope ever granted to this client for this user — not
        # just the 3 scopes this flow asked for. oauthlib's fetch_token()
        # rejects that as "scope has changed" even though every requested
        # scope (gmail.send included) is still present. Relax the check
        # rather than the scope actually granted.
        import os

        os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"
        if code_verifier:
            flow.fetch_token(code=code, code_verifier=code_verifier)
        else:
            flow.fetch_token(code=code)
    except Exception as exc:
        log.warning("email_accounts.oauth_callback.token_fetch_failed", error=str(exc))
        return RedirectResponse(url=_frontend_settings_url(success=False))

    creds = flow.credentials

    calendar_email: Optional[str] = None
    display_name: Optional[str] = None
    try:
        resp = http_requests.get(
            "https://www.googleapis.com/oauth2/v1/userinfo",
            headers={"Authorization": f"Bearer {creds.token}"},
            timeout=5,
        )
        if resp.status_code == 200:
            data = resp.json()
            calendar_email = data.get("email")
            display_name = data.get("name")
    except Exception:
        pass

    expiry: Optional[datetime] = None
    if creds.expiry:
        expiry = (
            creds.expiry.replace(tzinfo=None)
            if creds.expiry.tzinfo is not None
            else creds.expiry
        )

    if not calendar_email:
        return RedirectResponse(url=_frontend_settings_url(success=False))

    try:
        _assert_mailbox_connect_allowed(
            db, org_id, target_provider="gmail", target_email=calendar_email
        )
    except ValueError as exc:
        log.warning(
            "email_accounts.oauth_callback.mode_gate_rejected",
            org_id=str(org_id),
            error=str(exc),
        )
        return RedirectResponse(url=_frontend_settings_url(success=False))

    try:
        EmailAccountService.upsert_from_oauth(
            db,
            org_id=org_id,
            provider="gmail",
            email=calendar_email,
            access_token=creds.token,
            refresh_token=creds.refresh_token or "",
            token_expiry=expiry,
            display_name=display_name,
        )
    except Exception as exc:
        log.error(
            "email_accounts.oauth_callback.persist_failed",
            org_id=str(org_id),
            error=str(exc),
        )
        return RedirectResponse(url=_frontend_settings_url(success=False))

    log.info(
        "email_accounts.oauth_connected",
        org_id=str(org_id),
        email=calendar_email,
    )
    return RedirectResponse(url=_frontend_settings_url(success=True))


@api_router.get("", response_model=list[EmailAccountOut])
async def list_email_accounts(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
    tenant=Depends(get_current_tenant),
):
    org_id = uuid.UUID(str(tenant["organization_id"]))
    rows = EmailAccountService.list_accounts(db, org_id)
    return [EmailAccountOut.model_validate(r) for r in rows]


@api_router.delete("/{account_id}")
async def delete_email_account(
    account_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN)),
):
    from modules.calendar.encryption import decrypt_token

    org_id = uuid.UUID(str(tenant["organization_id"]))
    row = EmailAccountService.get_account(db, org_id, account_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Email account not found")

    try:
        import requests as http_requests

        token = decrypt_token(row.access_token_enc)
        http_requests.post(
            "https://oauth2.googleapis.com/revoke",
            params={"token": token},
            timeout=5,
        )
    except Exception:
        pass

    deleted = EmailAccountService.delete_account(db, org_id, account_id)
    return {"deleted": deleted}


@api_router.post("/{account_id}/test")
async def test_email_account(
    account_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN)),
):
    org_id = uuid.UUID(str(tenant["organization_id"]))
    user = AuthRepository.get_user_by_id(db, current_user["sub"])
    if user is None or not user.email:
        raise HTTPException(status_code=400, detail="No email on current user profile")

    try:
        EmailAccountService.test_connection(
            db, org_id, account_id, to_email=user.email
        )
    except ValueError:
        raise HTTPException(status_code=404, detail="Email account not found")
    except Exception as exc:
        log.warning("email_accounts.test_failed", error=str(exc))
        raise HTTPException(status_code=502, detail="Failed to send test email") from exc

    return {"sent": True}
