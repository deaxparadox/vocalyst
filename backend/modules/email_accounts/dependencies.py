"""FastAPI dependencies for email accounts."""

from __future__ import annotations

from functools import lru_cache

from modules.email_accounts.service import EmailAccountService


@lru_cache(maxsize=1)
def get_email_account_service() -> EmailAccountService:
    return EmailAccountService()
