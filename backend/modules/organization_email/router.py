"""Organization email (SES sender identity) management endpoints.

Mounted under ``/api/v1/organization/email-settings``.

Routes
------
GET  /organization/email-settings                      -> current settings (or null)
PUT  /organization/email-settings                      -> save sender name/email
POST /organization/email-settings/verify               -> trigger SES verification
GET  /organization/email-settings/verification-status  -> poll SES status
POST /organization/email-settings/test                 -> send test email (verified only)
"""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from common.logging import get_logger
from common.security.authorization import requires
from common.security.roles import Role
from database.dependencies import get_db
from modules.auth.tenant import get_current_tenant
from modules.organization_email.model import STATUS_VERIFIED
from modules.organization_email.schema import (
    OrganizationEmailSettingsOut,
    OrganizationEmailSettingsUpdate,
    OrganizationEmailTestSend,
    OrganizationEmailTestSendOut,
    VerificationStatusOut,
)
from modules.organization_email.service import OrganizationEmailService

log = get_logger("organization_email.router")

router = APIRouter(prefix="/organization/email-settings", tags=["Organization Email"])


def _org_uuid(tenant) -> uuid.UUID:
    return uuid.UUID(str(tenant["organization_id"]))


@router.get("", response_model=Optional[OrganizationEmailSettingsOut])
async def get_email_settings(
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    """Return the org's SES sender settings, or null if never configured."""
    row = OrganizationEmailService.get_settings(db, _org_uuid(tenant))
    if row is None:
        return None
    return OrganizationEmailSettingsOut.model_validate(row)


@router.put("", response_model=OrganizationEmailSettingsOut)
async def save_email_settings(
    data: OrganizationEmailSettingsUpdate,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN)),
):
    """Create or update the org's sender identity (name + email)."""
    row = OrganizationEmailService.save_settings(
        db,
        org_id=_org_uuid(tenant),
        sender_name=data.sender_name,
        sender_email=str(data.sender_email),
    )
    return OrganizationEmailSettingsOut.model_validate(row)


@router.post("/verify", response_model=VerificationStatusOut)
async def verify_email(
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN)),
):
    """Trigger AWS SES verification for the configured sender email."""
    try:
        row = OrganizationEmailService.trigger_verification(db, _org_uuid(tenant))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return VerificationStatusOut(
        verification_status=row.verification_status,
        verified=row.verification_status == STATUS_VERIFIED,
        sender_email=row.sender_email,
        verification_requested_at=row.verification_requested_at,
        last_verification_check_at=row.last_verification_check_at,
        verification_error=row.verification_error,
        verified_at=row.verified_at,
    )


@router.get("/verification-status", response_model=VerificationStatusOut)
async def verification_status(
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN)),
):
    """Poll AWS SES for the current verification status of the sender email."""
    try:
        row = OrganizationEmailService.check_verification_status(
            db, _org_uuid(tenant)
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return VerificationStatusOut(
        verification_status=row.verification_status,
        verified=row.verification_status == STATUS_VERIFIED,
        sender_email=row.sender_email,
        verification_requested_at=row.verification_requested_at,
        last_verification_check_at=row.last_verification_check_at,
        verification_error=row.verification_error,
        verified_at=row.verified_at,
    )


@router.post("/test", response_model=OrganizationEmailTestSendOut)
async def send_test_email(
    data: OrganizationEmailTestSend,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN)),
):
    """Send a test email using the org's verified sender identity."""
    try:
        OrganizationEmailService.send_test_email(
            db,
            _org_uuid(tenant),
            str(data.to_email),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return OrganizationEmailTestSendOut()
