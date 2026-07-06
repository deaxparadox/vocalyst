"""Email routing — the single place that decides *how* an application email
goes out: AWS SES or the organization's connected mailbox.

Every outbound application email (campaign sends, AI auto-replies, meeting
confirmations, and any future email feature) must go through
:meth:`EmailRoutingService.send` rather than calling
``OrganizationEmailService`` or ``EmailAccountService`` directly for
sending. This keeps the two of them fully decoupled from one another and
from the org-wide mode concept:

* :mod:`modules.email_accounts.service` — mailbox connections, OAuth,
  token lifecycle. Knows nothing about SES or ``sending_mode``.
* :mod:`modules.organization_email.service` — SES sender identity and
  verification lifecycle. Knows nothing about mailboxes or ``sending_mode``.
* This module — owns the ``sending_mode`` concept end-to-end (read/write)
  and the dispatch decision. Depends on both of the above; neither depends
  back on this module or on each other.

``sending_mode`` is physically persisted as a column on the existing
``organization_email_settings`` row (one row per org already exists there)
purely to avoid a single-column migration/table of its own — but it is
read and written exclusively through this service.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from common.logging import get_logger
from modules.email_accounts.providers.base import SentEmail
from modules.organization_email.repository import OrganizationEmailRepository

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

log = get_logger("email_routing.service")

MODE_SES = "ses"
MODE_MAILBOX = "mailbox"
SENDING_MODES = (MODE_SES, MODE_MAILBOX)

_NOT_CONFIGURED_MESSAGE = (
    "Email sending mode is not configured for this organization. Choose "
    "AWS SES or Customer Mailbox in Settings → Integrations."
)


class EmailRoutingService:
    # Re-exposed as class attributes so callers can write
    # ``EmailRoutingService.MODE_SES`` without a separate module import.
    MODE_SES = MODE_SES
    MODE_MAILBOX = MODE_MAILBOX
    SENDING_MODES = SENDING_MODES

    # ------------------------------------------------------------------ #
    # Mode configuration
    # ------------------------------------------------------------------ #

    @staticmethod
    def get_mode(db: "Session", org_id: uuid.UUID) -> str | None:
        """Return the org's configured sending mode, or ``None`` if unset."""
        row = OrganizationEmailRepository.get_for_org(db, org_id)
        return row.sending_mode if row is not None else None

    @staticmethod
    def set_mode(db: "Session", org_id: uuid.UUID, mode: str) -> str:
        """Set the org's sending mode, creating the settings row if needed.

        Switching modes never mutates mailbox or SES state — each channel's
        own health signal (``EmailAccount.is_active`` / SES
        ``verification_status``) is untouched by a mode change, so switching
        back is instant with no reconnect or re-verification required.
        """
        if mode not in SENDING_MODES:
            raise ValueError(f"Invalid email sending mode: {mode!r}")

        row = OrganizationEmailRepository.get_for_org(db, org_id)
        if row is None:
            row = OrganizationEmailRepository.create(db, org_id, sending_mode=mode)
        else:
            row.sending_mode = mode
            row = OrganizationEmailRepository.save(db, row)

        log.info("email_routing.mode_set", org_id=str(org_id), mode=mode)
        return row.sending_mode

    # ------------------------------------------------------------------ #
    # Dispatch
    # ------------------------------------------------------------------ #

    @staticmethod
    def send(
        db: "Session",
        org_id: uuid.UUID,
        *,
        to: str,
        subject: str,
        text_body: str,
        html_body: str | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
    ) -> SentEmail:
        """Send an application email via the org's configured channel.

        Raises ``ValueError`` when the mode is unset, when SES is the mode
        but the sender isn't verified, or when Mailbox is the mode but no
        mailbox is connected. There is deliberately no cross-mode fallback —
        SES and Mailbox are mutually exclusive by design.
        """
        from modules.email_accounts.service import EmailAccountService
        from modules.organization_email.service import OrganizationEmailService

        mode = EmailRoutingService.get_mode(db, org_id)

        if mode == MODE_SES:
            return OrganizationEmailService.send_customer_email(
                db,
                org_id,
                to=to,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
                in_reply_to=in_reply_to,
                references=references,
            )

        if mode == MODE_MAILBOX:
            return EmailAccountService.send_via_active_account(
                db,
                org_id,
                to=to,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
                in_reply_to=in_reply_to,
                references=references,
            )

        raise ValueError(_NOT_CONFIGURED_MESSAGE)
