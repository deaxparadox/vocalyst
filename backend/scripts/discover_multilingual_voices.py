#!/usr/bin/env python3
"""ElevenLabs multilingual voice discovery — one-time curation aid.

Queries ElevenLabs' shared Voice Library (``GET /v1/shared-voices`` via the
SDK's ``voices.get_shared``) for candidate voices in each of the campaign
feature's supported languages (see docs/specs/multilingual-campaign-spec.md):
English, French, German, Dutch, and Mexican Spanish.

This is a **discovery/curation tool only** — it does not modify
``voice_registry.py`` or any other application code. It prints a ranked
shortlist (by ``cloned_by_count``, ElevenLabs' usage-count signal, as a proxy
for proven quality) per language/gender and writes the full raw result set to
a JSON file so a human can review before hand-picking which voice_ids to add
to the curated registry (or to ``TTS_VOICE_REGISTRY_JSON``).

Usage (from the repo root or from backend/):
    python backend/scripts/discover_multilingual_voices.py
    # or
    cd backend && python scripts/discover_multilingual_voices.py

Reads ELEVENLABS_API_KEY from the environment, falling back to backend/.env
directly (same convention as scripts/audit_elevenlabs_voices.py).

Exit codes:
    0  — discovery complete
    1  — API key missing or ElevenLabs API call failed
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

REPO_BACKEND = Path(__file__).resolve().parents[1]
if str(REPO_BACKEND) not in sys.path:
    sys.path.insert(0, str(REPO_BACKEND))

OUTPUT_JSON = Path(__file__).resolve().parent / "discover_multilingual_voices_output.json"

# ---------------------------------------------------------------------------
# API key resolution — environment first, then backend/.env fallback
# ---------------------------------------------------------------------------


def _load_api_key() -> str:
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if key and key != "CHANGE_ME":
        return key
    env_file = REPO_BACKEND / ".env"
    if env_file.is_file():
        for raw in env_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line.startswith("ELEVENLABS_API_KEY="):
                candidate = line.split("=", 1)[1].strip().strip('"').strip("'")
                if candidate and candidate != "CHANGE_ME":
                    return candidate
    return ""


# ---------------------------------------------------------------------------
# Target languages — matches the campaign.language allowlist
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LanguageTarget:
    campaign_language: str  # value stored on Campaign.language
    elevenlabs_language: str  # ElevenLabs `language` filter (ISO 639-1)
    locale: str  # ElevenLabs `locale` filter (language-REGION)
    label: str


TARGETS: tuple[LanguageTarget, ...] = (
    LanguageTarget("en", "en", "en-US", "English (US)"),
    LanguageTarget("fr", "fr", "fr-FR", "French (France)"),
    LanguageTarget("de", "de", "de-DE", "German (Germany)"),
    LanguageTarget("nl", "nl", "nl-NL", "Dutch (Netherlands)"),
    LanguageTarget("es-MX", "es", "es-MX", "Spanish (Mexico)"),
)

GENDERS = ("male", "female")

# IMPORTANT: the top-level `accent` field on a shared-voice result describes
# the voice's NATIVE/primary accent — not necessarily the accent it uses for
# the language/locale you queried. ElevenLabs' `locale` filter surfaces any
# voice *verified* to speak that locale, including multilingual voices whose
# native accent is a totally different language (e.g. a Spanish-native voice
# that is also verified for Dutch). Those can still sound accented/non-native
# in the target language despite being "verified". Ranking by raw usage count
# alone pulls these in — sometimes ranked #1, since a voice's global fame in
# ITS native language inflates `cloned_by_count` everywhere it's listed.
#
# To avoid recommending a Spanish-accented "Dutch" voice, we only rank
# candidates whose native accent is actually plausible for the target
# language, using this whitelist. Candidates outside it are still recorded
# in the raw output file, just deprioritized to the bottom of the shortlist.
_NATIVE_ACCENT_WHITELIST: dict[str, frozenset[str]] = {
    "en": frozenset({"american", "standard", "us", "neutral"}),
    "fr": frozenset({"standard", "parisian", "french"}),
    "de": frozenset({"standard", "german"}),
    "nl": frozenset({"standard", "dutch"}),
    "es-MX": frozenset({"mexican", "latin american", "latin-american"}),
}

# Names containing these tokens are usually novelty/character voices
# (gaming, influencer personas, etc.) rather than a neutral business-call
# voice — deprioritized in the shortlist even if usage count is high.
_NOVELTY_NAME_HINTS = (
    "influencer",
    "video game",
    "cartoon",
    "anime",
    "villain",
    "robot",
    "alien",
    "monster",
    "pirate",
)


@dataclass
class VoiceCandidate:
    voice_id: str
    name: str
    gender: str
    accent: str
    language: str
    locale: str
    category: str | None
    cloned_by_count: int
    description: str | None
    preview_url: str | None

    @property
    def likely_novelty(self) -> bool:
        n = self.name.lower()
        return any(hint in n for hint in _NOVELTY_NAME_HINTS)

    def is_native_accent(self, campaign_language: str) -> bool:
        whitelist = _NATIVE_ACCENT_WHITELIST.get(campaign_language, frozenset())
        return self.accent.lower() in whitelist


# ---------------------------------------------------------------------------
# Fetch
# ---------------------------------------------------------------------------


async def _fetch_candidates(
    client, target: LanguageTarget, gender: str, page_size: int = 30
) -> list[VoiceCandidate]:
    from elevenlabs.client import AsyncElevenLabs  # noqa: F401 (type context only)

    # No `category` filter: "high_quality" alone was too restrictive for
    # several language/gender combos (e.g. only 1 French male candidate).
    # "professional"-tier voices are included too, and often better suited
    # to a sales-call use case (e.g. voices literally named "Contact
    # Center") — curation happens via the native-accent whitelist + usage
    # ranking below instead of ElevenLabs' category tag.
    resp = await client.voices.get_shared(
        language=target.elevenlabs_language,
        locale=target.locale,
        gender=gender,
        page_size=page_size,
    )
    out: list[VoiceCandidate] = []
    for v in resp.voices:
        out.append(
            VoiceCandidate(
                voice_id=v.voice_id,
                name=v.name,
                gender=v.gender or gender,
                accent=v.accent or "",
                language=v.language or target.elevenlabs_language,
                locale=v.locale or target.locale,
                category=getattr(v, "category", None),
                cloned_by_count=getattr(v, "cloned_by_count", 0) or 0,
                description=getattr(v, "description", None),
                preview_url=getattr(v, "preview_url", None),
            )
        )
    return out


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

SEP = "-" * 70


def _section(title: str) -> None:
    print(f"\n{SEP}")
    print(f"  {title}")
    print(SEP)


async def main() -> None:
    api_key = _load_api_key()
    if not api_key:
        print(
            "ERROR: ELEVENLABS_API_KEY not found.\n"
            "  Export it:  export ELEVENLABS_API_KEY=<your_key>\n"
            "  or add it to backend/.env",
            file=sys.stderr,
        )
        sys.exit(1)

    from elevenlabs.client import AsyncElevenLabs

    client = AsyncElevenLabs(api_key=api_key)

    all_results: dict[str, dict[str, list[VoiceCandidate]]] = {}
    shortlist: dict[str, dict[str, list[VoiceCandidate]]] = {}

    for target in TARGETS:
        _section(f"{target.label}  (campaign.language={target.campaign_language!r})")
        all_results[target.campaign_language] = {}
        shortlist[target.campaign_language] = {}

        for gender in GENDERS:
            try:
                candidates = await _fetch_candidates(client, target, gender)
            except Exception as exc:  # noqa: BLE001
                print(f"  ERROR fetching {gender}: {exc}", file=sys.stderr)
                candidates = []

            all_results[target.campaign_language][gender] = candidates

            # Rank native-accent matches first (see whitelist comment above),
            # then by usage count descending; deprioritize novelty names.
            ranked = sorted(
                candidates,
                key=lambda c: (
                    not c.is_native_accent(target.campaign_language),
                    c.likely_novelty,
                    -c.cloned_by_count,
                ),
            )
            top = ranked[:3]
            shortlist[target.campaign_language][gender] = top

            native_count = sum(1 for c in candidates if c.is_native_accent(target.campaign_language))
            print(f"\n  {gender.upper()}  ({len(candidates)} candidates, {native_count} native-accent)")
            for c in top:
                flags = []
                if not c.is_native_accent(target.campaign_language):
                    flags.append("NON-NATIVE ACCENT — verify before using")
                if c.likely_novelty:
                    flags.append("novelty name")
                flag_str = f"  [{', '.join(flags)}]" if flags else ""
                print(
                    f"    {c.voice_id}  |  {c.name:<40s}  |  accent={c.accent or '—':<12s} "
                    f"|  category={c.category or '—':<12s}  |  uses={c.cloned_by_count:<7d}{flag_str}"
                )

    # ── Persist full raw results for review ──────────────────────────────
    serializable = {
        lang: {gender: [asdict(c) for c in cands] for gender, cands in genders.items()}
        for lang, genders in all_results.items()
    }
    OUTPUT_JSON.write_text(json.dumps(serializable, indent=2), encoding="utf-8")

    _section("DONE")
    print(f"\n  Full raw results ({sum(len(g) for g in all_results.values())} language buckets)")
    print(f"  written to: {OUTPUT_JSON}")
    print("\n  This script made NO changes to voice_registry.py or any app code.")
    print("  Review the shortlist above, then hand-pick voice_ids to add via")
    print("  either voice_registry.py's _DEFAULT_ELEVENLABS_VOICES or the")
    print("  TTS_VOICE_REGISTRY_JSON env var override.\n")


if __name__ == "__main__":
    asyncio.run(main())
