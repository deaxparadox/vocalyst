"""SES SMTP sender for organization-scoped outbound email.

Uses the shared AWS SES SMTP relay (``AWS_SES_SMTP_*``) with a per-org From
identity (``sender_name`` + verified ``sender_email``). Separate from platform
transactional mail in :mod:`common.email.mailer`.
"""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from config.settings import settings


def ses_smtp_configured() -> bool:
    return bool(
        settings.AWS_SES_SMTP_HOST
        and settings.AWS_SES_SMTP_USER
        and settings.AWS_SES_SMTP_PASS
    )


def _build_message(
    *,
    from_name: str,
    from_email: str,
    to: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
    in_reply_to: str | None = None,
    references: str | None = None,
) -> EmailMessage:
    msg = EmailMessage()
    domain = from_email.split("@")[1] if "@" in from_email else "aifficient.co"
    msg["Message-ID"] = make_msgid(domain=domain)
    msg["From"] = formataddr((from_name, from_email))
    msg["To"] = to
    msg["Subject"] = subject
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
    if references:
        msg["References"] = references
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    return msg


def _send_sync(message: EmailMessage) -> None:
    context = ssl.create_default_context()
    with smtplib.SMTP(
        settings.AWS_SES_SMTP_HOST,
        settings.AWS_SES_SMTP_PORT,
        timeout=20,
    ) as server:
        server.ehlo()
        server.starttls(context=context)
        server.ehlo()
        server.login(settings.AWS_SES_SMTP_USER, settings.AWS_SES_SMTP_PASS)
        server.send_message(message)


def send_org_email(
    *,
    from_name: str,
    from_email: str,
    to: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
    in_reply_to: str | None = None,
    references: str | None = None,
) -> dict:
    """Send synchronously via SES SMTP with an org-scoped From identity."""
    if not ses_smtp_configured():
        raise RuntimeError("AWS SES SMTP is not configured")
    msg = _build_message(
        from_name=from_name,
        from_email=from_email,
        to=to,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        in_reply_to=in_reply_to,
        references=references,
    )
    _send_sync(msg)
    return {"message_id": msg["Message-ID"]}
