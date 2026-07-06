"""Org-wide email sending mode endpoints.

Mounted under ``/api/v1/email-routing``.

Routes
------
GET /email-routing/mode  -> current sending mode (or null if unset)
PUT /email-routing/mode  -> set the sending mode ("ses" | "mailbox")
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from common.logging import get_logger
from common.security.authorization import requires
from common.security.roles import Role
from database.dependencies import get_db
from modules.auth.tenant import get_current_tenant
from modules.email_routing.schema import EmailSendingModeOut, EmailSendingModeUpdate
from modules.email_routing.service import EmailRoutingService

log = get_logger("email_routing.router")

router = APIRouter(prefix="/email-routing", tags=["Email Routing"])


def _org_uuid(tenant) -> uuid.UUID:
    return uuid.UUID(str(tenant["organization_id"]))


@router.get("/mode", response_model=EmailSendingModeOut)
async def get_sending_mode(
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    """Return the org's current email sending mode, or null if unset."""
    mode = EmailRoutingService.get_mode(db, _org_uuid(tenant))
    return EmailSendingModeOut(sending_mode=mode)


@router.put("/mode", response_model=EmailSendingModeOut)
async def set_sending_mode(
    data: EmailSendingModeUpdate,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN)),
):
    """Set the org's email sending mode (AWS SES or Customer Mailbox)."""
    org_id = _org_uuid(tenant)
    mode = EmailRoutingService.set_mode(db, org_id, data.sending_mode)
    log.info("email_routing.mode_updated", org_id=str(org_id), mode=mode)
    return EmailSendingModeOut(sending_mode=mode)
