"""Gmail API sender using a connected EmailAccount."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from common.logging import get_logger
from config.settings import settings
from modules.calendar.encryption import decrypt_token, encrypt_token
from modules.email_accounts.model import EmailAccount
from modules.email_accounts.providers.base import SentEmail

log = get_logger("email_accounts.gmail")

_GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"


class GmailSender:
    """Send email via Gmail API as the connected mailbox."""

    def __init__(self, account: EmailAccount, db=None) -> None:
        self._account = account
        self._db = db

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
        creds = self._build_credentials()
        msg = self._build_message(
            to=to,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            in_reply_to=in_reply_to,
            references=references,
        )
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        from googleapiclient import discovery

        svc = discovery.build("gmail", "v1", credentials=creds, cache_discovery=False)
        sent = svc.users().messages().send(userId="me", body={"raw": raw}).execute()
        return SentEmail(
            message_id=msg["Message-ID"],
            provider_message_id=sent.get("id"),
            thread_id=sent.get("threadId"),
        )

    def _build_message(
        self,
        *,
        to: str,
        subject: str,
        text_body: str,
        html_body: str | None,
        in_reply_to: str | None,
        references: str | None,
    ) -> EmailMessage:
        msg = EmailMessage()
        domain = (
            self._account.email.split("@")[1]
            if "@" in self._account.email
            else "gmail.com"
        )
        msg["Message-ID"] = make_msgid(domain=domain)
        from_name = self._account.display_name or self._account.email.split("@")[0]
        msg["From"] = formataddr((from_name, self._account.email))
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

    def _build_credentials(self):
        """Build and refresh Google credentials from the encrypted DB row."""
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        access_token = decrypt_token(self._account.access_token_enc)
        refresh_token = decrypt_token(self._account.refresh_token_enc)

        creds = Credentials(
            token=access_token,
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=settings.GOOGLE_CLIENT_ID,
            client_secret=settings.GOOGLE_CLIENT_SECRET,
            scopes=[_GMAIL_SEND_SCOPE],
        )

        if self._account.token_expiry:
            expiry = self._account.token_expiry
            if expiry.tzinfo is not None:
                expiry = expiry.replace(tzinfo=None)
            creds.expiry = expiry

        now_utc_naive = datetime.utcnow()
        needs_refresh = (
            creds.expiry is None
            or creds.expiry <= now_utc_naive + timedelta(minutes=5)
        )
        if needs_refresh:
            log.info("email_accounts.gmail.token_refreshing", email=self._account.email)
            creds.refresh(Request())
            if self._db is not None and creds.token:
                self._account.access_token_enc = encrypt_token(creds.token)
                if creds.expiry:
                    expiry_to_store = creds.expiry
                    if expiry_to_store.tzinfo is not None:
                        expiry_to_store = expiry_to_store.replace(tzinfo=None)
                    self._account.token_expiry = expiry_to_store
                try:
                    self._db.commit()
                except Exception as exc:
                    log.warning("email_accounts.gmail.token_persist_failed", error=str(exc))

        return creds
