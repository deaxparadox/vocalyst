#!/usr/bin/env python3
"""ElevenLabs voice inventory audit — Phase 3.

Validates the 12 curated voice IDs in voice_registry.py against the live
ElevenLabs account, scans for AU/CA-accented voices suitable for the country
map, and reports any stale IDs.

Usage (from the repo root or from backend/):
    python backend/scripts/audit_elevenlabs_voices.py
    # or
    cd backend && python scripts/audit_elevenlabs_voices.py

Reads ELEVENLABS_API_KEY from the environment.  If not already exported, the
script falls back to reading backend/.env directly.

Exit codes:
    0  — audit complete (stale IDs are reported but do not cause non-zero exit)
    1  — API key missing or ElevenLabs API call failed
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Path setup — allow importing from the backend package
# ---------------------------------------------------------------------------

REPO_BACKEND = Path(__file__).resolve().parents[1]
if str(REPO_BACKEND) not in sys.path:
    sys.path.insert(0, str(REPO_BACKEND))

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
# ElevenLabs API helpers (synchronous httpx)
# ---------------------------------------------------------------------------

def _fetch_voices(api_key: str) -> list[dict[str, Any]]:
    import httpx  # local import — available in backend venv

    url = "https://api.elevenlabs.io/v1/voices?show_legacy=true"
    headers = {
        "xi-api-key": api_key,
        "Accept": "application/json",
    }
    try:
        resp = httpx.get(url, headers=headers, timeout=30.0)
        resp.raise_for_status()
        return resp.json().get("voices", [])
    except httpx.HTTPStatusError as exc:
        print(
            f"\nERROR: ElevenLabs API returned {exc.response.status_code}: "
            f"{exc.response.text[:200]}",
            file=sys.stderr,
        )
        sys.exit(1)
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        sys.exit(1)

# ---------------------------------------------------------------------------
# Registry snapshot — imported from the live module
# ---------------------------------------------------------------------------

from modules.tts.voice_registry import _DEFAULT_ELEVENLABS_VOICES  # noqa: E402

# AU / CA accent keywords matched against ElevenLabs labels
_AU_CA_ACCENT_KEYWORDS = frozenset(
    {
        "australian",
        "australian english",
        "new zealand",
        "new zealand english",
        "canadian",
        "canadian english",
    }
)
_AU_CA_NAME_KEYWORDS = ("australia", "australian", "canada", "canadian", "new zealand")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

SEP = "-" * 62

def _section(title: str) -> None:
    print(f"\n{SEP}")
    print(f"  {title}")
    print(SEP)

def _labels(voice: dict) -> dict[str, str]:
    return voice.get("labels") or {}

def _is_au_ca(voice: dict) -> bool:
    accent = _labels(voice).get("accent", "").lower()
    name = voice.get("name", "").lower()
    desc = (voice.get("description") or "").lower()
    if accent in _AU_CA_ACCENT_KEYWORDS:
        return True
    if any(kw in desc for kw in _AU_CA_NAME_KEYWORDS):
        return True
    return False

# ---------------------------------------------------------------------------
# Main report
# ---------------------------------------------------------------------------

def main() -> None:
    api_key = _load_api_key()
    if not api_key:
        print(
            "ERROR: ELEVENLABS_API_KEY not found.\n"
            "  Export it:  export ELEVENLABS_API_KEY=<your_key>\n"
            "  or add it to backend/.env",
            file=sys.stderr,
        )
        sys.exit(1)

    print("Fetching voices from ElevenLabs account …")
    voices = _fetch_voices(api_key)
    print(f"  {len(voices)} voice(s) accessible to this account.")

    by_id: dict[str, dict] = {v["voice_id"]: v for v in voices}
    registry_ids: set[str] = {v.voice_id for v in _DEFAULT_ELEVENLABS_VOICES}

    # ── 1. Registry validation ────────────────────────────────────────────────

    _section(f"REGISTRY VALIDATION  ({len(_DEFAULT_ELEVENLABS_VOICES)} curated voices)")
    print()

    valid_rows: list[tuple] = []
    stale_rows: list[tuple] = []

    for rv in _DEFAULT_ELEVENLABS_VOICES:
        found = rv.voice_id in by_id
        api = by_id.get(rv.voice_id, {})
        api_name   = api.get("name", "—")
        api_labels = _labels(api)
        api_gender = api_labels.get("gender", "—")
        api_accent = api_labels.get("accent", "—")

        ok_sym = "OK" if found else "!!"
        status = "VALID    " if found else "NOT FOUND"

        # Flag mismatches in name/gender recorded in ElevenLabs vs. our registry
        notes = []
        if found and api_name != rv.name:
            notes.append(f"EL name='{api_name}'")
        if found and api_gender and api_gender.lower() not in (rv.gender, "—"):
            notes.append(f"EL gender='{api_gender}'")
        note_str = f"  [{', '.join(notes)}]" if notes else ""

        print(
            f"  {ok_sym} {status}  {rv.name:<10s}  {rv.gender:<6s}  "
            f"{rv.accent}  {rv.voice_id}{note_str}"
        )
        (valid_rows if found else stale_rows).append(
            (rv.name, rv.gender, rv.accent, rv.voice_id, api_name, api_gender, api_accent)
        )

    total = len(_DEFAULT_ELEVENLABS_VOICES)
    print(f"\n  Valid: {len(valid_rows)}/{total}    Stale: {len(stale_rows)}/{total}")

    if stale_rows:
        print("\n  STALE IDs — these voice_ids are NOT in the ElevenLabs account:")
        print("  (Update voice_registry.py or TTS_VOICE_REGISTRY_JSON with the correct IDs)")
        for name, gender, accent, vid, *_ in stale_rows:
            print(f"    {name} ({gender}, {accent}):  OLD={vid}")
        # Try to suggest replacements by name
        print("\n  Possible replacements from your account (same name, any gender):")
        for name, gender, accent, vid, *_ in stale_rows:
            matches = [
                v for v in voices
                if v.get("name", "").lower() == name.lower() and v["voice_id"] not in registry_ids
            ]
            if matches:
                for m in matches:
                    ml = _labels(m)
                    print(
                        f"    {name}: NEW={m['voice_id']}  "
                        f"(EL name='{m['name']}', gender={ml.get('gender','?')}, "
                        f"accent={ml.get('accent','?')})"
                    )
            else:
                print(f"    {name}: no match by name found in account")

    # ── 2. AU / CA voice scan ─────────────────────────────────────────────────

    _section("AU / CA ACCENT SCAN  (voices for country map)")
    au_ca = [v for v in voices if _is_au_ca(v)]
    print()

    if au_ca:
        print(f"  Found {len(au_ca)} AU/CA accented voice(s):\n")
        for v in sorted(au_ca, key=lambda x: (_labels(x).get("accent", ""), x.get("name", ""))):
            lbl = _labels(v)
            gender = lbl.get("gender", "?")
            accent = lbl.get("accent", "?")
            desc = (v.get("description") or "")[:72]
            print(f"  {v['name']:<22s}  {gender:<6s}  {accent:<22s}  {v['voice_id']}")
            if desc:
                print(f"      {desc}")
        print()
        print("  Use matching voice_ids in VOICE_COUNTRY_MAP_JSON, e.g.:")
        print('  {"AU": {"female": "<au_female_id>", "male": "<au_male_id>", "accent": "AU"}}')
    else:
        print("  No AU/CA accented voices found in this account.")
        print()
        print("  Options:")
        print("  A) Clone/import AU/CA voices in ElevenLabs, then add their IDs here.")
        print("  B) Use fallback='US' or fallback='GB' in VOICE_COUNTRY_MAP_JSON:")
        print('     {"AU": {"male": null, "female": null, "accent": "AU", "fallback": "US"}}')
        print('     {"CA": {"male": null, "female": null, "accent": "CA", "fallback": "US"}}')

    # ── 3. Full account voice list ────────────────────────────────────────────

    _section("FULL ACCOUNT VOICE LIST  (* = in curated registry)")
    print()
    for v in sorted(voices, key=lambda x: x.get("name", "").lower()):
        lbl    = _labels(v)
        gender = lbl.get("gender", "")
        accent = lbl.get("accent", "")
        tag    = " *" if v["voice_id"] in registry_ids else ""
        print(
            f"  {v['name']:<26s}  {gender:<7s}  {accent:<22s}  {v['voice_id']}{tag}"
        )

    # ── 4. JSON snippet for copy-paste ────────────────────────────────────────

    if stale_rows or au_ca:
        _section("ACTION ITEMS")
        if stale_rows:
            print("\n  1. Fix stale registry IDs in voice_registry.py")
            print("     (or override with TTS_VOICE_REGISTRY_JSON env var)")
        if au_ca:
            print(f"\n  2. Add {len(au_ca)} AU/CA voice(s) to VOICE_COUNTRY_MAP_JSON")
        if stale_rows:
            print("\n  3. Re-run this script after updating IDs to confirm 12/12 valid")

    print(f"\n{SEP}\n  Audit complete.\n{SEP}\n")


if __name__ == "__main__":
    main()
