#!/usr/bin/env python3
"""Generate playbook field content from a company website + a short brief (CLI).

Operator utility: given a company URL and a free-text brief, scrape the site,
ask the LLM to draft a full playbook, validate it against the real
``CreatePlaybookInput`` schema, and print labeled, copy-paste-ready sections.
It does NOT create the playbook (paste/edit/save in the UI, pick a voice there).

The generation logic lives in ``modules/playbook/generator.py`` and is shared
with the public ``POST /playbooks/generate`` endpoint. This file is just the
terminal front-end (argument parsing + labeled formatting).

Spec: docs/specs/playbook-generator-spec.md

Run in the BACKEND venv (needs firecrawl + OpenAI + settings), from backend/:

    ../venv/alex-backend/bin/python3 scripts/generate_playbook.py \
        --url https://www.example.com \
        --brief "book a 15-min discovery call for their marketing services"
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

# --- make `backend/` importable when run as `python scripts/generate_playbook.py` ---
_BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from dotenv import load_dotenv

load_dotenv(_BACKEND_ROOT / ".env")

from modules.playbook.generator import (  # noqa: E402
    DEFAULT_FRAMEWORK,
    DEFAULT_MAX_PAGES,
    DEFAULT_PERSONA,
    PlaybookGenerationError,
    generate_playbook_draft,
    parse_playbook,  # re-exported for tests/back-compat
)
from modules.playbook.schema import CreatePlaybookInput  # noqa: E402

# Back-compat alias: the CLI historically raised ``GeneratorError``.
GeneratorError = PlaybookGenerationError

__all__ = ["parse_playbook", "format_output", "GeneratorError", "main"]


# ---------------------------------------------------------------------------
# Format output (labeled, copy-paste) — terminal-only presentation
# ---------------------------------------------------------------------------


def format_output(pb: CreatePlaybookInput, *, url: str) -> str:
    """Render the validated playbook as labeled sections for copy-paste into the UI."""
    lines: list[str] = []

    def section(label: str, value: str | None) -> None:
        lines.append(f"=== {label} ===")
        lines.append((value or "").strip() or "(none)")
        lines.append("")

    lines.append(f"# Playbook draft for {url}")
    lines.append("# Review/edit before saving; pick a voice in the UI.")
    lines.append("")

    section("NAME", pb.name)
    section("FRAMEWORK", pb.framework)
    section("PERSONA", pb.persona_name)
    section("AGENT NAME", pb.agent_name)
    section("COMPANY NAME", pb.company_name)
    section("COMPANY INTRO", pb.company_intro)
    section("COMPANY DESCRIPTION", pb.company_description)
    section("VALUE PROPOSITION", pb.value_proposition)
    section("OPENING LINE", pb.opening_line)
    section("DEFAULT OBJECTIVE", pb.default_objective)

    lines.append("=== QUALIFICATION FIELDS ===")
    if pb.fields:
        for i, f in enumerate(pb.fields, 1):
            req = "yes" if f.required else "no"
            lines.append(
                f"  {i}. {f.display_name} (key: {f.key}, weight: {f.weight}, required: {req})"
            )
            if f.description:
                lines.append(f"     {f.description.strip()}")
    else:
        lines.append("  (none)")
    lines.append("")

    lines.append("=== OBJECTIONS ===")
    if pb.objections:
        for o in pb.objections:
            trigger = f' | trigger: "{o.objection_trigger}"' if o.objection_trigger else ""
            lines.append(f"  - type: {o.objection_type or 'custom'}{trigger}")
            lines.append(f"    response: {o.objection_response.strip()}")
            if o.fallback_response:
                lines.append(f"    fallback: {o.fallback_response.strip()}")
    else:
        lines.append("  (none)")
    lines.append("")

    lines.append("=== NOTE ===")
    lines.append("Pick a voice in the UI. Review every field for accuracy before saving.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate copy-paste playbook content from a website + brief."
    )
    parser.add_argument("--url", required=True, help="Company website URL.")
    parser.add_argument(
        "--brief", required=True, help="Free-text goal/instruction for the campaign."
    )
    parser.add_argument(
        "--framework",
        default=DEFAULT_FRAMEWORK,
        choices=["BANT", "MEDDICC", "CUSTOM"],
        help=f"Qualification framework (default: {DEFAULT_FRAMEWORK}).",
    )
    parser.add_argument(
        "--persona", default=DEFAULT_PERSONA, help=f"Persona (default: {DEFAULT_PERSONA})."
    )
    parser.add_argument(
        "--agent-name", default=None, help="AI caller name (default: model proposes one)."
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=DEFAULT_MAX_PAGES,
        help=f"Max pages to scrape (default: {DEFAULT_MAX_PAGES}).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    print(f"Generating playbook for {args.url} (this takes ~20-30s) …", file=sys.stderr)
    try:
        playbook = asyncio.run(
            generate_playbook_draft(
                url=args.url,
                brief=args.brief,
                framework=args.framework,
                persona=args.persona,
                agent_name=args.agent_name,
                max_pages=args.max_pages,
            )
        )
    except PlaybookGenerationError as exc:
        print(f"\nERROR: {exc.message}", file=sys.stderr)
        return 1
    print(format_output(playbook, url=args.url))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
