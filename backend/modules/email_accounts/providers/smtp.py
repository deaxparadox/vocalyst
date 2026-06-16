"""SMTP fallback — sends from platform infrastructure."""

from __future__ import annotations

from common.email.mailer import send_email as smtp_send
from modules.email_accounts.providers.base import EmailProvider, SentEmail


class SmtpSender:
    """Wraps the existing platform SMTP mailer."""

    def send_email(
        self,
        *,
        to: str,
        subject: str,
        text_body: str,
        html_body: str | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
    ) -> SentEmail:
        result = smtp_send(
            to=to,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            in_reply_to=in_reply_to,
            references=references,
        )
        return SentEmail(message_id=result.get("message_id", ""))
