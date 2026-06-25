"""Configurable country-to-voice mapping for country-based voice resolution.

The entire country map is sourced from the VOICE_COUNTRY_MAP_JSON environment
variable. No built-in country codes, voice IDs, fallback chains, or accent
labels exist in this module.

Behavior when VOICE_COUNTRY_MAP_JSON is empty or missing
---------------------------------------------------------
``_load_map()`` returns an empty dict. Every ``get_entry()`` call returns None.
``VoiceResolver`` falls through to ``P4 unresolved`` and the caller uses
``settings.ELEVENLABS_VOICE_ID`` — restoring the pre-feature behavior exactly.

See .env.example for the full JSON schema and a ready-to-use sample
configuration for US, GB, AU, and CA.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from common.logging import get_logger
from config.settings import settings

log = get_logger("tts.voice_country_map")


# ---------------------------------------------------------------------------
# Entry type
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CountryVoiceEntry:
    """Per-country voice configuration read from VOICE_COUNTRY_MAP_JSON.

    Fields
    ------
    male:     ElevenLabs voice_id to use when agent gender is "male".
    female:   ElevenLabs voice_id to use when agent gender is "female".
    accent:   Label logged in structured events (e.g. "US", "UK").
    fallback: ISO 3166-1 alpha-2 code to try when male/female is None.
    """

    male: str | None
    female: str | None
    accent: str
    fallback: str | None = None

    def get_voice_id(self, gender: str) -> str | None:
        """Return the configured voice_id for ``'male'`` or ``'female'``."""
        return self.male if gender == "male" else self.female


# ---------------------------------------------------------------------------
# Configuration loading — no built-in defaults
# ---------------------------------------------------------------------------

def _load_map() -> dict[str, CountryVoiceEntry]:
    """Build the active country-to-voice map from VOICE_COUNTRY_MAP_JSON.

    Returns an empty dict when the env var is unset, empty, or malformed.
    An empty map means every ``get_entry()`` call returns None and the resolver
    falls back to ``settings.ELEVENLABS_VOICE_ID``.

    VOICE_COUNTRY_MAP_JSON must be a JSON object whose keys are ISO 3166-1
    alpha-2 country codes and whose values contain:

        male     (str | null) — ElevenLabs voice_id for male selection
        female   (str | null) — ElevenLabs voice_id for female selection
        accent   (str)        — accent label; defaults to the country code
        fallback (str | null) — fallback country code when voice_id is null
    """
    raw = (getattr(settings, "VOICE_COUNTRY_MAP_JSON", "") or "").strip()
    if not raw:
        return {}

    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        log.warning("tts.voice_country_map.bad_json")
        return {}

    if not isinstance(data, dict):
        log.warning("tts.voice_country_map.not_object")
        return {}

    out: dict[str, CountryVoiceEntry] = {}
    for raw_code, item in data.items():
        country_code = raw_code.strip().upper()
        if not isinstance(item, dict):
            log.warning(
                "tts.voice_country_map.bad_entry",
                country=country_code,
            )
            continue
        try:
            out[country_code] = CountryVoiceEntry(
                male=item.get("male") or None,
                female=item.get("female") or None,
                accent=str(item.get("accent") or country_code),
                fallback=item.get("fallback") or None,
            )
        except (KeyError, TypeError):
            log.warning(
                "tts.voice_country_map.bad_entry",
                country=country_code,
            )

    log.info(
        "tts.voice_country_map.loaded",
        countries=sorted(out.keys()),
        count=len(out),
    )
    return out


# Built once at import time — same lifecycle as settings.
_COUNTRY_VOICE_MAP: dict[str, CountryVoiceEntry] = _load_map()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_entry(country_code: str) -> CountryVoiceEntry | None:
    """Return the entry for an ISO 3166-1 alpha-2 code, or None.

    Returns None when:
    - VOICE_COUNTRY_MAP_JSON is empty or unset (no configured countries).
    - The country code is not present in the configured map.

    Lookup is case-insensitive.
    """
    return _COUNTRY_VOICE_MAP.get(country_code.upper())


def get_voice_country_map() -> dict[str, CountryVoiceEntry]:
    """Return the active map built from VOICE_COUNTRY_MAP_JSON.

    Returns an empty dict when VOICE_COUNTRY_MAP_JSON is unset.
    Intended for inspection and testing — do not mutate the returned dict.
    """
    return _COUNTRY_VOICE_MAP
