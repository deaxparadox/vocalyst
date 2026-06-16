"""Email provider abstraction for customer-owned sending."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass
class SentEmail:
    """Result of a successful outbound send."""

    message_id: str
    provider_message_id: str | None = None
    thread_id: str | None = None


class EmailProvider(Protocol):
    def send_email(
        self,
        *,
        to: str,
        subject: str,
        text_body: str,
        html_body: str | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
    ) -> SentEmail: ...
