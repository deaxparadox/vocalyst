"""Resolve EmailProvider implementations from EmailAccount rows."""

from __future__ import annotations

from modules.email_accounts.model import EmailAccount
from modules.email_accounts.providers.base import EmailProvider
from modules.email_accounts.providers.gmail import GmailSender
from modules.email_accounts.providers.microsoft import MicrosoftGraphSender
from modules.email_accounts.providers.smtp import SmtpSender


def provider_for(account: EmailAccount, db=None) -> EmailProvider:
    if account.provider == "gmail":
        return GmailSender(account, db=db)
    if account.provider == "microsoft":
        return MicrosoftGraphSender(account, db=db)
    raise ValueError(f"Unsupported email provider: {account.provider!r}")


def smtp_fallback() -> EmailProvider:
    return SmtpSender()
