"""Configurable voice registry.

Maps human-readable voice names to provider voice ids so the UI can offer
friendly dropdowns (Gender → Accent → Voice) without users ever needing to
know a raw ElevenLabs voice id.

Design goals
------------
* **Future-proof providers.** ``VoiceProvider`` is an open vocabulary. Today
  only ElevenLabs is wired end-to-end, but the registry shape (and the
  ``provider`` field on every voice) lets OpenAI TTS / Azure Speech / custom
  providers be added later without schema changes.
* **Configurable, not hardcoded in the UI.** The frontend fetches this
  registry from ``GET /api/v1/tts/voice-registry`` — voice ids never live in
  the client bundle. Operators can also override the curated defaults via the
  ``TTS_VOICE_REGISTRY_JSON`` env var (a JSON list of voice dicts) to add,
  remove, or correct entries without a code change.
* **Live catalog still works.** The same endpoint can merge ElevenLabs' live
  ``/voices`` list for advanced users; the curated registry is the reliable
  baseline.

The curated ElevenLabs ids below are the well-known public/premade voices.
Because ElevenLabs occasionally reuses ids across its default library, treat
these as sensible defaults that operators can override via the env var above
or that advanced users can bypass with a custom Voice ID on the playbook.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from common.logging import get_logger
from config.settings import settings

log = get_logger("tts.voice_registry")


# ---------------------------------------------------------------------------
# Vocabularies
# ---------------------------------------------------------------------------

VOICE_PROVIDER_ELEVENLABS = "elevenlabs"
VOICE_PROVIDER_OPENAI = "openai"
VOICE_PROVIDER_AZURE = "azure"
VOICE_PROVIDER_CUSTOM = "custom"

# Providers the system *accepts* on a playbook. Only ElevenLabs is fully
# wired into the live call path today; the rest are reserved so the field and
# UI can grow without a migration.
SUPPORTED_VOICE_PROVIDERS = frozenset(
    {
        VOICE_PROVIDER_ELEVENLABS,
        VOICE_PROVIDER_OPENAI,
        VOICE_PROVIDER_AZURE,
        VOICE_PROVIDER_CUSTOM,
    }
)

# Providers whose voices we can actually synthesize right now.
ENABLED_VOICE_PROVIDERS = frozenset({VOICE_PROVIDER_ELEVENLABS})

DEFAULT_VOICE_PROVIDER = VOICE_PROVIDER_ELEVENLABS

GENDER_MALE = "male"
GENDER_FEMALE = "female"
ALL_GENDERS = frozenset({GENDER_MALE, GENDER_FEMALE})

# Accent vocabulary surfaced in the UI dropdown. US and UK are the primary
# supported accents for voice selection and playbook configuration.
ACCENT_US = "US"
ACCENT_UK = "UK"
# AU is used for registry filtering and VOICE_COUNTRY_MAP_JSON routing.
# Excluded from ALL_ACCENTS (the UI dropdown) until an AU female voice is
# available — at which point both AU genders can be offered in the UI.
ACCENT_AU = "AU"
ALL_ACCENTS = (
    ACCENT_US,
    ACCENT_UK,
)


@dataclass(frozen=True)
class RegistryVoice:
    """A curated, human-friendly voice entry."""

    provider: str
    voice_id: str
    name: str
    gender: str
    accent: str
    language: str = "en"
    description: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return {
            "provider": self.provider,
            "voice_id": self.voice_id,
            "name": self.name,
            "gender": self.gender,
            "accent": self.accent,
            "language": self.language,
            "description": self.description,
        }


# ---------------------------------------------------------------------------
# Curated default registry
# ---------------------------------------------------------------------------
#
# These are the friendly voices offered out of the box. Operators can extend
# or override this set via ``TTS_VOICE_REGISTRY_JSON`` (see ``_load_overrides``).

_DEFAULT_ELEVENLABS_VOICES: tuple[RegistryVoice, ...] = (
    # ── US Female ─────────────────────────────────────────────────────────
    # American-accented female voices verified in the connected account.
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="EXAVITQu4vr4xnSDxMaL",
        name="Sarah",
        gender=GENDER_FEMALE,
        accent=ACCENT_US,
        description="Mature, reassuring American female voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="cgSgspJ2msm6clMCkdW9",
        name="Jessica",
        gender=GENDER_FEMALE,
        accent=ACCENT_US,
        description="Warm, friendly American female voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="XrExE9yKIg1WjnnlVkGX",
        name="Matilda",
        gender=GENDER_FEMALE,
        accent=ACCENT_US,
        description="Professional American female voice.",
    ),
    # ── US Male ───────────────────────────────────────────────────────────
    # American-accented male voices verified in the connected account.
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="SOYHLrjzK2X1ezoPC6cr",
        name="Arthur",
        gender=GENDER_MALE,
        accent=ACCENT_US,
        description="Confident American male voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="N2lVS1w4EtoT3dr4eOWO",
        name="Callum",
        gender=GENDER_MALE,
        accent=ACCENT_US,
        description="Husky, distinctive American male voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="nPczCjzI2devNBz1zQrb",
        name="Brian",
        gender=GENDER_MALE,
        accent=ACCENT_US,
        description="Deep, resonant American male voice.",
    ),
    # ── UK Female ─────────────────────────────────────────────────────────
    # British-accented female voices verified in the connected account.
    # Charlotte (QrjqRcZWGRzghe6ZPmh2) replaces the previous stale entry.
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="lcMyyd2HUfFzxdCaC4Ta",
        name="Rachel",
        gender=GENDER_FEMALE,
        accent=ACCENT_UK,
        description="Warm, natural British female voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="exsUS4vynmxd379XN4yO",
        name="Bella",
        gender=GENDER_FEMALE,
        accent=ACCENT_UK,
        description="Soft, friendly British female voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="QrjqRcZWGRzghe6ZPmh2",
        name="Charlotte",
        gender=GENDER_FEMALE,
        accent=ACCENT_UK,
        description="Clear, professional British female voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="Xb7hH8MSUJpSbSDYk0k2",
        name="Sophie",
        gender=GENDER_FEMALE,
        accent=ACCENT_UK,
        description="Clear British female voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="pFZP5JQG7iQjIQuC4Bku",
        name="Emma",
        gender=GENDER_FEMALE,
        accent=ACCENT_UK,
        description="Friendly British female voice.",
    ),
    # ── UK Male ───────────────────────────────────────────────────────────
    # British-accented male voices verified in the connected account.
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="XZEfcFyBnzsNJrdvkWdI",
        name="Adam",
        gender=GENDER_MALE,
        accent=ACCENT_UK,
        description="Deep, steady British male voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="Iwr5uai9ZpKy4XMRJc3w",
        name="Josh",
        gender=GENDER_MALE,
        accent=ACCENT_UK,
        description="Natural British male voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="j57KDF72L6gxbLk4sOo5",
        name="Daniel",
        gender=GENDER_MALE,
        accent=ACCENT_UK,
        description="Confident, articulate British male voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="JBFqnCBsd6RMkjVDRZzb",
        name="George",
        gender=GENDER_MALE,
        accent=ACCENT_UK,
        description="Mature British male voice.",
    ),
    # ── AU Male ───────────────────────────────────────────────────────────
    # The only Australian-accented voice in this account. No AU female is
    # available; AU female calls use a fallback in VOICE_COUNTRY_MAP_JSON.
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="IKne3meq5aSn9XLyUdCD",
        name="Charlie",
        gender=GENDER_MALE,
        accent=ACCENT_AU,
        description="Confident, energetic Australian male voice.",
    ),
    # ── French (fr) ───────────────────────────────────────────────────────
    # Discovered via ElevenLabs' shared Voice Library (get_shared), curated
    # for native accent + usage, and verified with a real synthesis call.
    # See backend/scripts/discover_multilingual_voices.py.
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="FL0d5832ACnJkBaedeKX",
        name="Florian",
        gender=GENDER_MALE,
        accent="standard",
        language="fr",
        description="Warm, professional French male narrator voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="mbQbIR5Rvn4QUOMKfqNg",
        name="Stephane",
        gender=GENDER_MALE,
        accent="standard",
        language="fr",
        description="Joyful, enthusiastic French male voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="ebRwkdEFVZIx2A6YucFh",
        name="Stella",
        gender=GENDER_FEMALE,
        accent="standard",
        language="fr",
        description="Clear French narration voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="6FXyooAOTqUK8m2HWm32",
        name="Marine",
        gender=GENDER_FEMALE,
        accent="parisian",
        language="fr",
        description="Premium conversational Parisian French voice.",
    ),
    # ── German (de) ───────────────────────────────────────────────────────
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="Gvd9RXquQXWjTYwBivjq",
        name="Robin",
        gender=GENDER_MALE,
        accent="standard",
        language="de",
        description="Warm German narrator voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="GZckiELWRyqX481UWTDl",
        name="Hannes",
        gender=GENDER_MALE,
        accent="standard",
        language="de",
        description="Grounded, intimate German male voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="E13qNLHLLuVPKQvesCoy",
        name="Clara",
        gender=GENDER_FEMALE,
        accent="standard",
        language="de",
        description="Warm, clear, calm German female voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="Z7EQwZlWLHEUmVlc3zrw",
        name="Nadine",
        gender=GENDER_FEMALE,
        accent="standard",
        language="de",
        description="Friendly, conversational German female voice.",
    ),
    # ── Dutch (nl) ────────────────────────────────────────────────────────
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="Jn7U4vF8ZkmjZIZRn4Uk",
        name="John",
        gender=GENDER_MALE,
        accent="standard",
        language="nl",
        description="Clear, professional Dutch male voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="lyMhRNSScIYS9YRQitfK",
        name="Yme",
        gender=GENDER_MALE,
        accent="standard",
        language="nl",
        description="Professional Dutch male voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="XJa38TJgDqYhj5mYbSJA",
        name="Bella",
        gender=GENDER_FEMALE,
        accent="standard",
        language="nl",
        description="Customer-support-styled Dutch female voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="SXBL9NbvTrjsJQYay2kT",
        name="Melanie",
        gender=GENDER_FEMALE,
        accent="standard",
        language="nl",
        description="Engaging, authentic Dutch narrator voice.",
    ),
    # ── Spanish, Mexico (es-MX) ───────────────────────────────────────────
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="HMMu0XoIm7ib2e6V02E3",
        name="Alonso",
        gender=GENDER_MALE,
        accent="mexican",
        language="es-MX",
        description="Steady, professional Mexican Spanish male voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="EgYNzoqPUFlQOBv5O6y2",
        name="Iago",
        gender=GENDER_MALE,
        accent="mexican",
        language="es-MX",
        description="Neutral, reliable Mexican Spanish male voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="twZzvyYIl5ntDHC1Vatv",
        name="Angelica",
        gender=GENDER_FEMALE,
        accent="mexican",
        language="es-MX",
        description="Friendly, energetic, professional Mexican Spanish female voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="9Godp7dNohUvXk6qp0gS",
        name="Regina",
        gender=GENDER_FEMALE,
        accent="mexican",
        language="es-MX",
        description="Contact-center-styled Mexican Spanish female voice.",
    ),
    # ── Hindi (hi) ────────────────────────────────────────────────────────
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="fVuuCHMDnFUgutKVLPo1",
        name="Pavan",
        gender=GENDER_MALE,
        accent="standard",
        language="hi",
        description="Deep, warm, polished Hindi male voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="C9mPSTSfiDpIm4wTghYI",
        name="Sunny",
        gender=GENDER_MALE,
        accent="standard",
        language="hi",
        description="Dramatic, gripping Hindi male voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="06llJPvI62CjqSWOX9Gp",
        name="Pari",
        gender=GENDER_FEMALE,
        accent="standard",
        language="hi",
        description="Warm, relatable Hindi female voice.",
    ),
    RegistryVoice(
        provider=VOICE_PROVIDER_ELEVENLABS,
        voice_id="e6h2ged6ThVk1jTnIwnC",
        name="Riya",
        gender=GENDER_FEMALE,
        accent="standard",
        language="hi",
        description="Elegant Hindi ad-narration female voice.",
    ),
)


def _load_overrides() -> tuple[RegistryVoice, ...]:
    """Parse ``TTS_VOICE_REGISTRY_JSON`` into extra/override voices.

    The env var (when set) is a JSON array of objects with at least
    ``voice_id``, ``name``, ``gender`` and ``accent``. ``provider`` defaults
    to ElevenLabs and ``language`` to ``en``. Entries with the same
    ``(provider, voice_id)`` as a default replace it.
    """

    raw = getattr(settings, "TTS_VOICE_REGISTRY_JSON", "") or ""
    raw = raw.strip()
    if not raw:
        return ()
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        log.warning("tts.voice_registry.bad_override_json")
        return ()
    if not isinstance(data, list):
        log.warning("tts.voice_registry.override_not_list")
        return ()

    out: list[RegistryVoice] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        try:
            out.append(
                RegistryVoice(
                    provider=str(
                        item.get("provider") or DEFAULT_VOICE_PROVIDER
                    ).lower(),
                    voice_id=str(item["voice_id"]),
                    name=str(item["name"]),
                    gender=str(item["gender"]).lower(),
                    accent=str(item["accent"]),
                    language=str(item.get("language") or "en"),
                    description=item.get("description"),
                )
            )
        except (KeyError, TypeError):
            log.warning("tts.voice_registry.bad_override_entry", entry=item)
            continue
    return tuple(out)


def _build_registry() -> tuple[RegistryVoice, ...]:
    overrides = _load_overrides()
    by_key: dict[tuple[str, str], RegistryVoice] = {}
    for v in _DEFAULT_ELEVENLABS_VOICES:
        by_key[(v.provider, v.voice_id)] = v
    for v in overrides:
        by_key[(v.provider, v.voice_id)] = v
    return tuple(by_key.values())


# Built once at import; the override env var is read at process start which
# matches how the rest of ``settings`` behaves.
_REGISTRY: tuple[RegistryVoice, ...] = _build_registry()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def list_voices(
    *,
    provider: str | None = None,
    gender: str | None = None,
    accent: str | None = None,
) -> list[RegistryVoice]:
    """Return curated voices, optionally filtered by provider/gender/accent."""

    out = list(_REGISTRY)
    if provider:
        out = [v for v in out if v.provider == provider.lower()]
    if gender:
        out = [v for v in out if v.gender == gender.lower()]
    if accent:
        out = [v for v in out if v.accent == accent]
    return out


def get_voice(provider: str, voice_id: str) -> RegistryVoice | None:
    """Look up a curated voice by provider + id (``None`` if not curated)."""

    provider = (provider or DEFAULT_VOICE_PROVIDER).lower()
    for v in _REGISTRY:
        if v.provider == provider and v.voice_id == voice_id:
            return v
    return None


def is_supported_provider(provider: str | None) -> bool:
    return bool(provider) and provider.lower() in SUPPORTED_VOICE_PROVIDERS


def is_enabled_provider(provider: str | None) -> bool:
    return bool(provider) and provider.lower() in ENABLED_VOICE_PROVIDERS


def provider_catalog() -> list[dict[str, object]]:
    """Describe known providers for the UI (enabled = synthesizable today)."""

    labels = {
        VOICE_PROVIDER_ELEVENLABS: "ElevenLabs",
        VOICE_PROVIDER_OPENAI: "OpenAI TTS",
        VOICE_PROVIDER_AZURE: "Azure Speech",
        VOICE_PROVIDER_CUSTOM: "Custom Provider",
    }
    order = (
        VOICE_PROVIDER_ELEVENLABS,
        VOICE_PROVIDER_OPENAI,
        VOICE_PROVIDER_AZURE,
        VOICE_PROVIDER_CUSTOM,
    )
    return [
        {
            "id": p,
            "label": labels[p],
            "enabled": p in ENABLED_VOICE_PROVIDERS,
        }
        for p in order
    ]
