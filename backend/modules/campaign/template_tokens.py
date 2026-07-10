"""Shared ``{{token}}`` placeholder vocabulary for campaign content.

Single source of truth for every channel that renders lead-personalized
templates — email and LinkedIn today, future channels later — plus the
AI translate-assist endpoint, which needs the same vocabulary to verify a
translation didn't drop or mangle a placeholder.
"""

from __future__ import annotations

import re

#: All recognised ``{{token}}`` names, mapped to the key they resolve from the
#: lead context dict. Order here controls validation error messages.
TOKEN_MAP: dict[str, str] = {
    "firstName": "first_name",
    "lastName": "last_name",
    "company": "company",
    "jobTitle": "job_title",
    "email": "email",
    "phone": "phone",
    "name": "name",
}

KNOWN_TOKENS: frozenset[str] = frozenset(TOKEN_MAP)
TOKEN_RE = re.compile(r"\{\{(\w+)\}\}")


def find_tokens(text: str) -> list[str]:
    """Return every ``{{token}}`` name referenced in *text*, in order (duplicates kept)."""

    return TOKEN_RE.findall(text)


def validate_tokens(text: str, *, field_name: str = "text") -> list[str]:
    """Return error messages for any unrecognised ``{{token}}`` in *text*."""

    errors: list[str] = []
    for token in find_tokens(text):
        if token not in KNOWN_TOKENS:
            errors.append(
                f"{field_name}: unknown template token '{{{{ {token} }}}}'"
            )
    return errors


def missing_tokens_after_translation(original: str, translated: str) -> list[str]:
    """Known tokens present in *original* but missing verbatim from *translated*.

    Used by the translate-assist endpoint to catch an LLM translation
    mangling a placeholder (extra whitespace, case change, or translating
    the token name itself) before the draft is shown to the user.
    """

    original_tokens = {t for t in find_tokens(original) if t in KNOWN_TOKENS}
    translated_tokens = set(find_tokens(translated))
    return sorted(original_tokens - translated_tokens)
