"""Phone number utilities — country extraction from E.164 numbers.

Wraps the `phonenumbers` library for safe, failure-tolerant country detection.
Intentionally minimal: one public function, no side effects, never raises.

The module logs only the first 4 characters of a phone number (e.g. "+142")
to avoid writing PII to structured log streams.
"""

from __future__ import annotations

import phonenumbers

from common.logging import get_logger

log = get_logger("telephony.phone_utils")


def detect_country(e164_number: str) -> str | None:
    """Return the ISO 3166-1 alpha-2 country code for an E.164 phone number.

    Returns None when:
    - The input is empty or None.
    - The number cannot be parsed by the phonenumbers library.
    - The library cannot determine a region code from the parsed number.
    - Any unexpected exception occurs during parsing.

    Never raises — callers can always treat a None return as "country unknown"
    and continue with their fallback logic.

    Examples:
        detect_country("+14155551234")   -> "US"
        detect_country("+447700900123")  -> "GB"
        detect_country("+61412345678")   -> "AU"
        detect_country("+16135551234")   -> "CA"
        detect_country("+353861234567")  -> "IE"
        detect_country("invalid")        -> None
        detect_country("")               -> None
    """
    if not e164_number or not isinstance(e164_number, str):
        return None
    try:
        parsed = phonenumbers.parse(e164_number)
        region = phonenumbers.region_code_for_number(parsed)
        return region or None
    except Exception:
        log.warning(
            "telephony.phone_utils.parse_failed",
            number_prefix=(e164_number[:4] if len(e164_number) >= 4 else "?"),
        )
        return None
