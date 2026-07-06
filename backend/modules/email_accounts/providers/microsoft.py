"""Microsoft Graph sender using a connected EmailAccount.

Sends via the delegated ``Mail.Send`` permission, i.e. as the connected
user's own mailbox (``POST /me/sendMail``) — never as an app-wide sender.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from email.utils import make_msgid

import requests

from common.logging import get_logger
from config.settings import settings
from modules.calendar.encryption import decrypt_token, encrypt_token
from modules.email_accounts.model import EmailAccount
from modules.email_accounts.providers.base import SentEmail

log = get_logger("email_accounts.microsoft")

_GRAPH_SCOPES = [
    "https://graph.microsoft.com/Mail.Send",
    "https://graph.microsoft.com/User.Read",
]
_GRAPH_SEND_MAIL_URL = "https://graph.microsoft.com/v1.0/me/sendMail"
_TOKEN_REFRESH_SKEW = timedelta(minutes=5)
_MAX_THROTTLE_RETRIES = 1
_MAX_THROTTLE_DELAY_SECONDS = 10.0

# Must stay "common", not a specific tenant ID — see the matching constant
# in microsoft_router.py for why a tenant-specific authority breaks both
# other-tenant work/school accounts and personal Microsoft accounts.
_MICROSOFT_AUTHORITY = "https://login.microsoftonline.com/common"


class MicrosoftGraphSender:
    """Send email via Microsoft Graph as the connected mailbox."""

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
        # Graph's /me/sendMail only honours "x-" prefixed custom internet
        # message headers; it does not accept standard In-Reply-To/
        # References headers, so true RFC 822 threading isn't available
        # through this endpoint. No current caller passes these for the
        # Microsoft provider (campaign sends omit them; conversation
        # replies go through the org's SES sender), so this is a
        # documented gap rather than a functional regression.
        access_token = self._get_valid_access_token()
        domain = (
            self._account.email.split("@")[1]
            if "@" in self._account.email
            else "outlook.com"
        )
        message_id = make_msgid(domain=domain)

        payload = {
            "message": {
                "subject": subject,
                "body": {
                    "contentType": "HTML" if html_body else "Text",
                    "content": html_body or text_body,
                },
                "toRecipients": [{"emailAddress": {"address": to}}],
            },
            "saveToSentItems": "true",
        }

        resp = self._post_with_throttle_retry(access_token, payload)
        resp.raise_for_status()

        # /me/sendMail returns 202 Accepted with no body — Graph does not
        # hand back the created message's id in this flow.
        return SentEmail(message_id=message_id, provider_message_id=None, thread_id=None)

    def _post_with_throttle_retry(self, access_token: str, payload: dict):
        """POST to Graph, retrying once on 429 so a transient rate-limit
        doesn't get treated as a broken connection (send_via_sender marks
        the account inactive on any exception from send_email)."""
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        for attempt in range(_MAX_THROTTLE_RETRIES + 1):
            resp = requests.post(_GRAPH_SEND_MAIL_URL, headers=headers, json=payload, timeout=15)
            if resp.status_code != 429 or attempt == _MAX_THROTTLE_RETRIES:
                if resp.status_code == 429:
                    log.warning(
                        "email_accounts.microsoft.throttled",
                        email=self._account.email,
                        retry_after=resp.headers.get("Retry-After", "unknown"),
                    )
                return resp

            try:
                delay = min(float(resp.headers.get("Retry-After", 2)), _MAX_THROTTLE_DELAY_SECONDS)
            except (TypeError, ValueError):
                delay = 2.0
            log.warning(
                "email_accounts.microsoft.throttled_retrying",
                email=self._account.email,
                delay_seconds=delay,
                attempt=attempt + 1,
            )
            time.sleep(delay)

    def _get_valid_access_token(self) -> str:
        """Return a valid Graph access token, refreshing and persisting if needed."""
        access_token = decrypt_token(self._account.access_token_enc)

        expiry = self._account.token_expiry
        if expiry is not None and expiry.tzinfo is not None:
            expiry = expiry.replace(tzinfo=None)

        needs_refresh = expiry is None or expiry <= datetime.utcnow() + _TOKEN_REFRESH_SKEW
        if not needs_refresh:
            return access_token

        log.info("email_accounts.microsoft.token_refreshing", email=self._account.email)
        import msal

        refresh_token = decrypt_token(self._account.refresh_token_enc)
        app = msal.ConfidentialClientApplication(
            client_id=settings.MICROSOFT_CLIENT_ID,
            client_credential=settings.MICROSOFT_CLIENT_SECRET,
            authority=_MICROSOFT_AUTHORITY,
        )
        result = app.acquire_token_by_refresh_token(refresh_token, scopes=_GRAPH_SCOPES)

        if "access_token" not in result:
            raise RuntimeError(
                "Microsoft token refresh failed: "
                f"{result.get('error')}: {result.get('error_description')}"
            )

        new_access_token = result["access_token"]
        new_refresh_token = result.get("refresh_token", refresh_token)
        expires_in = result.get("expires_in", 3600)
        new_expiry = datetime.utcnow() + timedelta(seconds=expires_in)

        if self._db is not None:
            self._account.access_token_enc = encrypt_token(new_access_token)
            self._account.refresh_token_enc = encrypt_token(new_refresh_token)
            self._account.token_expiry = new_expiry
            try:
                self._db.commit()
            except Exception as exc:
                log.warning(
                    "email_accounts.microsoft.token_persist_failed", error=str(exc)
                )

        return new_access_token
