"""Country-based voice resolver.

Selects the most appropriate voice for an outbound call based on the lead's
E.164 phone number country code and the playbook's desired agent gender.
Designed to be called before CallAgentRunner is created; never called from
within the conversation or TTS pipeline.

This module contains resolution logic only. It has no knowledge of specific
countries, voice IDs, accents, or fallback chains — that data lives entirely
in VOICE_COUNTRY_MAP_JSON (read by config.voice_country_map).

Resolution priority
-------------------
P1  Country map — direct hit
    Country detected + entry exists in VOICE_COUNTRY_MAP_JSON + gendered
    voice_id is present.  source: SOURCE_COUNTRY_MAP.

P2  Country map — fallback country
    Entry in map but the gendered voice_id is None and entry.fallback points
    to a country that has one.  source: SOURCE_COUNTRY_MAP_FALLBACK.

P3  Registry gender match  [opt-in — COUNTRY_VOICE_REGISTRY_FALLBACK_ENABLED]
    Only active when COUNTRY_VOICE_REGISTRY_FALLBACK_ENABLED=True.  First
    curated voice in the registry matching the requested gender.
    source: SOURCE_REGISTRY_GENDER.

P4  Unresolved
    Default for all non-P1/P2 misses when the opt-in flag is off.  Caller
    uses ELEVENLABS_VOICE_ID.  source: SOURCE_UNRESOLVED.

Guaranteed P4 paths (COUNTRY_VOICE_REGISTRY_FALLBACK_ENABLED=False)
--------------------------------------------------------------------
- VOICE_COUNTRY_MAP_JSON is empty       → tts.voice_resolver.map_not_configured
- Country detection failed              → tts.voice_resolver.country_unknown
- Country not in map                    → tts.voice_resolver.country_not_in_map
- Country in map, null voice, no key    → tts.voice_resolver.no_map_voice

Guarantees
----------
- resolve() never raises.  All exceptions are caught, logged, and treated as
  SOURCE_UNRESOLVED.
- The resolver is stateless; construct a new instance per call (or reuse one
  instance — there is no shared mutable state).
- Playbook explicit voice_id is never touched here. The caller (service.py)
  is responsible for skipping the resolver when effective_voice_id is set.

Structured log events emitted
------------------------------
telephony.VOICE_COUNTRY_DETECTED      — country code extracted from phone number
telephony.VOICE_COUNTRY_RESOLVED      — final voice_id determined (P1 or P2)
telephony.VOICE_COUNTRY_FALLBACK      — P2 or P3 fallback path taken
telephony.VOICE_COUNTRY_SKIPPED       — P3 registry empty (opt-in path only)
tts.voice_resolver.map_not_configured — VOICE_COUNTRY_MAP_JSON is empty
tts.voice_resolver.country_unknown    — country detection failed
tts.voice_resolver.country_not_in_map — country detected but not in map
tts.voice_resolver.no_map_voice       — country in map but no voice for gender
tts.voice_resolver.provider_not_supported — non-enabled provider passed
tts.voice_resolver.unexpected_error   — safety net catch-all
"""

from __future__ import annotations

from dataclasses import dataclass

from common.logging import get_logger
from config.settings import settings
from config.voice_country_map import get_entry, get_voice_country_map
from modules.telephony.phone_utils import detect_country
from modules.tts.voice_registry import (
    ALL_GENDERS,
    ENABLED_VOICE_PROVIDERS,
    VOICE_PROVIDER_ELEVENLABS,
    get_voice,
    list_voices,
)

log = get_logger("tts.voice_resolver")

# ---------------------------------------------------------------------------
# Resolution source labels
# ---------------------------------------------------------------------------
# Defined as module constants so log queries and assertions are never broken
# by a bare string typo.

SOURCE_COUNTRY_MAP          = "country_map"
SOURCE_COUNTRY_MAP_FALLBACK = "country_map_fallback"
SOURCE_REGISTRY_GENDER      = "registry_gender"
SOURCE_UNRESOLVED           = "unresolved"


# ---------------------------------------------------------------------------
# Public types
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class VoiceResolution:
    """Result of a VoiceResolver.resolve() call.

    Attributes:
        voice_id:         ElevenLabs voice identifier, or None when unresolved.
        voice_name:       Human-readable name from the curated registry, or None
                          when the voice_id is not in the registry.
        provider:         Always the resolved provider string (e.g. "elevenlabs").
        accent:           Accent label from the country map or registry entry.
        country_detected: ISO 3166-1 alpha-2 code extracted from to_number,
                          or None when country detection failed.
        source:           Which priority level produced this result.
                          One of the SOURCE_* constants defined above.
    """

    voice_id: str | None = None
    voice_name: str | None = None
    provider: str = VOICE_PROVIDER_ELEVENLABS
    accent: str | None = None
    country_detected: str | None = None
    source: str = SOURCE_UNRESOLVED


# ---------------------------------------------------------------------------
# Resolver
# ---------------------------------------------------------------------------

class VoiceResolver:
    """Stateless service: map (phone_number, gender) → VoiceResolution.

    No country codes, voice IDs, or accent rules exist in this class.
    All mappings come from VOICE_COUNTRY_MAP_JSON via config.voice_country_map.
    All vocabulary constants come from modules.tts.voice_registry.

    Construct once and reuse, or construct per-call — no shared mutable state.
    """

    def resolve(
        self,
        *,
        to_number: str,
        gender: str | None = None,
        provider: str | None = None,
    ) -> VoiceResolution:
        """Resolve the best voice for a lead's phone number and gender.

        Args:
            to_number:  E.164 destination phone number (e.g. "+14155551234").
            gender:     "male" or "female" from playbook.voice_gender.
                        When None or unrecognised, falls back to
                        settings.COUNTRY_BASED_VOICE_DEFAULT_GENDER.
            provider:   Voice provider string (e.g. "elevenlabs").
                        Providers not in ENABLED_VOICE_PROVIDERS return
                        SOURCE_UNRESOLVED immediately.

        Returns:
            VoiceResolution. voice_id is None (source=SOURCE_UNRESOLVED) when
            no match is found; the caller should use settings.ELEVENLABS_VOICE_ID.
        """
        # --- Normalise default gender from settings ---
        default_gender = settings.COUNTRY_BASED_VOICE_DEFAULT_GENDER.lower()
        if default_gender not in ALL_GENDERS:
            # Guard: settings value is invalid; fall back to alphabetically
            # first member of ALL_GENDERS ("female" < "male").
            default_gender = min(ALL_GENDERS)

        effective_gender = (gender or default_gender).lower()
        if effective_gender not in ALL_GENDERS:
            effective_gender = default_gender

        effective_provider = (provider or VOICE_PROVIDER_ELEVENLABS).lower()

        if effective_provider not in ENABLED_VOICE_PROVIDERS:
            log.info(
                "tts.voice_resolver.provider_not_supported",
                provider=effective_provider,
            )
            return VoiceResolution(source=SOURCE_UNRESOLVED)

        to_prefix = to_number[:4] if len(to_number) >= 4 else to_number

        try:
            return self._resolve_internal(
                to_number=to_number,
                to_prefix=to_prefix,
                gender=effective_gender,
            )
        except Exception:
            log.exception(
                "tts.voice_resolver.unexpected_error",
                to_prefix=to_prefix,
            )
            return VoiceResolution(source=SOURCE_UNRESOLVED)

    # ------------------------------------------------------------------
    # Internal implementation — no country/voice knowledge here
    # ------------------------------------------------------------------

    def _resolve_internal(
        self,
        *,
        to_number: str,
        to_prefix: str,
        gender: str,
    ) -> VoiceResolution:
        # ── Empty map guard ────────────────────────────────────────────
        # Check upfront so every call gets a clear, distinct log event
        # rather than a cascade of country_not_in_map noise.
        if not get_voice_country_map():
            log.info(
                "tts.voice_resolver.map_not_configured",
                to_prefix=to_prefix,
            )
            return VoiceResolution(source=SOURCE_UNRESOLVED)

        # ── P1 setup: country detection ───────────────────────────────
        country = detect_country(to_number)

        if not country:
            log.info(
                "tts.voice_resolver.country_unknown",
                to_prefix=to_prefix,
            )
            if settings.COUNTRY_VOICE_REGISTRY_FALLBACK_ENABLED:
                return self._resolve_by_gender(
                    gender=gender,
                    country_detected=None,
                    to_prefix=to_prefix,
                )
            return VoiceResolution(source=SOURCE_UNRESOLVED)

        log.info(
            "telephony.VOICE_COUNTRY_DETECTED",
            to_prefix=to_prefix,
            country=country,
        )

        # ── P1: direct country map hit ─────────────────────────────────
        entry = get_entry(country)

        if entry is None:
            log.info(
                "tts.voice_resolver.country_not_in_map",
                country=country,
            )
            if settings.COUNTRY_VOICE_REGISTRY_FALLBACK_ENABLED:
                return self._resolve_by_gender(
                    gender=gender,
                    country_detected=country,
                    to_prefix=to_prefix,
                )
            return VoiceResolution(country_detected=country, source=SOURCE_UNRESOLVED)

        voice_id = entry.get_voice_id(gender)
        if voice_id:
            return self._finish(
                voice_id=voice_id,
                accent=entry.accent,
                country_detected=country,
                source=SOURCE_COUNTRY_MAP,
            )

        # ── P2: fallback country ───────────────────────────────────────
        if entry.fallback:
            fb_entry = get_entry(entry.fallback)
            if fb_entry:
                fb_voice_id = fb_entry.get_voice_id(gender)
                if fb_voice_id:
                    log.info(
                        "telephony.VOICE_COUNTRY_FALLBACK",
                        to_prefix=to_prefix,
                        from_country=country,
                        to_country=entry.fallback,
                        reason="no_native_voice",
                        gender=gender,
                        voice_id=fb_voice_id,
                    )
                    return self._finish(
                        voice_id=fb_voice_id,
                        accent=fb_entry.accent,
                        country_detected=country,
                        source=SOURCE_COUNTRY_MAP_FALLBACK,
                    )

        # Country is configured but has no usable voice for this gender
        # and no working fallback. P3 is opt-in only.
        log.info(
            "tts.voice_resolver.no_map_voice",
            country=country,
            gender=gender,
        )
        if settings.COUNTRY_VOICE_REGISTRY_FALLBACK_ENABLED:
            return self._resolve_by_gender(
                gender=gender,
                country_detected=country,
                to_prefix=to_prefix,
            )
        return VoiceResolution(country_detected=country, source=SOURCE_UNRESOLVED)

    def _resolve_by_gender(
        self,
        *,
        gender: str,
        country_detected: str | None,
        to_prefix: str,
    ) -> VoiceResolution:
        """P3: first registry voice matching the requested gender."""
        voices = list_voices(provider=VOICE_PROVIDER_ELEVENLABS, gender=gender)
        if not voices:
            log.info(
                "telephony.VOICE_COUNTRY_SKIPPED",
                reason="no_registry_voice_for_gender",
                gender=gender,
                country=country_detected,
                to_prefix=to_prefix,
            )
            return VoiceResolution(
                country_detected=country_detected,
                source=SOURCE_UNRESOLVED,
            )

        v = voices[0]
        log.info(
            "telephony.VOICE_COUNTRY_FALLBACK",
            to_prefix=to_prefix,
            from_country=country_detected,
            to_country=None,
            reason="registry_gender_fallback",
            gender=gender,
            voice_id=v.voice_id,
        )
        log.info(
            "telephony.VOICE_COUNTRY_RESOLVED",
            country=country_detected,
            accent=v.accent,
            voice_id=v.voice_id,
            voice_name=v.name,
            source=SOURCE_REGISTRY_GENDER,
        )
        return VoiceResolution(
            voice_id=v.voice_id,
            voice_name=v.name,
            provider=v.provider,
            accent=v.accent,
            country_detected=country_detected,
            source=SOURCE_REGISTRY_GENDER,
        )

    def _finish(
        self,
        *,
        voice_id: str,
        accent: str | None,
        country_detected: str | None,
        source: str,
    ) -> VoiceResolution:
        """Look up voice name from registry and emit VOICE_COUNTRY_RESOLVED."""
        registry_voice = get_voice(VOICE_PROVIDER_ELEVENLABS, voice_id)
        voice_name = registry_voice.name if registry_voice else None

        log.info(
            "telephony.VOICE_COUNTRY_RESOLVED",
            country=country_detected,
            accent=accent,
            voice_id=voice_id,
            voice_name=voice_name,
            source=source,
        )
        return VoiceResolution(
            voice_id=voice_id,
            voice_name=voice_name,
            provider=VOICE_PROVIDER_ELEVENLABS,
            accent=accent,
            country_detected=country_detected,
            source=source,
        )
