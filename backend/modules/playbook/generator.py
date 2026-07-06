"""Generate playbook draft content from a company website + a short brief.

Shared core used by BOTH the CLI (``scripts/generate_playbook.py``) and the
public HTTP endpoint (``POST /playbooks/generate``): scrape the site (without
persisting to the knowledge base), ask the LLM for a draft, and validate it
against the real :class:`CreatePlaybookInput` schema.

Spec: docs/specs/playbook-generator-spec.md
"""

from __future__ import annotations

import json
from urllib.parse import urlparse

from common.logging import get_logger
from config.settings import settings
from modules.ai.openai_client import OpenAIClient
from modules.ai.schema import ChatMessage, MessageRole
from modules.knowledge.crawler_service import CrawlerService
from modules.playbook.exceptions import PlaybookError
from modules.playbook.objections import ALL_OBJECTION_TYPES
from modules.playbook.schema import CreatePlaybookInput

log = get_logger("playbook.generator")

# Defaults / tuning knobs (safe behavioral defaults — see CLAUDE.md rule 4).
DEFAULT_FRAMEWORK = "BANT"
DEFAULT_PERSONA = "outbound_sdr"
DEFAULT_MAX_PAGES = 5
# Same-domain paths worth scraping for company/value-prop content (homepage first).
COMMON_PATHS = ["", "about", "about-us", "services", "what-we-do", "pricing", "contact"]
# Cap the site context fed to the LLM (chars). ~16k chars ≈ 4k tokens.
MAX_SITE_CHARS = 16_000
MAX_PAGE_CHARS = 6_000


class PlaybookGenerationError(PlaybookError):
    """Any expected failure while generating a draft (bad URL, crawl/LLM error).

    Defaults to 422 (the request was understood but could not be fulfilled);
    callers raise with an explicit ``status_code`` for upstream/network faults.
    """

    status_code = 422


# ---------------------------------------------------------------------------
# Fetch
# ---------------------------------------------------------------------------


def _candidate_urls(url: str, max_pages: int) -> list[str]:
    """Homepage first, then a few common same-domain pages, capped to max_pages."""
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        raise PlaybookGenerationError(
            f"Invalid URL (need scheme + host): {url!r}", status_code=400
        )
    base = f"{parsed.scheme}://{parsed.netloc}"
    seen: list[str] = []
    for path in COMMON_PATHS:
        candidate = base if not path else f"{base}/{path}"
        if candidate not in seen:
            seen.append(candidate)
    return seen[: max(1, max_pages)]


async def fetch_site(url: str, max_pages: int) -> str:
    """Scrape homepage + a few pages via Firecrawl WITHOUT persisting to the KB.

    Uses ``crawl_pages_parallel`` (scrape-only) — not ``crawl_website``, which
    would write documents into the knowledge base.
    """
    crawler = CrawlerService()
    if not crawler.is_configured():
        raise PlaybookGenerationError(
            "Website fetching is not configured (FIRECRAWL_API_KEY missing).",
            status_code=503,
        )

    candidates = _candidate_urls(url, max_pages)
    result = await crawler.crawl_pages_parallel(page_urls=candidates, workers=max_pages)

    chunks: list[str] = []
    total = 0
    for page in result.pages:
        markdown = (page.markdown or page.text or "").strip()
        if not markdown:
            continue
        markdown = markdown[:MAX_PAGE_CHARS]
        header = f"## PAGE: {page.title or page.source_url}\n{page.source_url}\n"
        block = header + markdown
        if total + len(block) > MAX_SITE_CHARS:
            block = block[: MAX_SITE_CHARS - total]
        chunks.append(block)
        total += len(block)
        if total >= MAX_SITE_CHARS:
            break

    if not chunks:
        raise PlaybookGenerationError(
            f"Could not read any content from {url!r} "
            f"({result.failed_pages} of {len(candidates)} pages failed).",
            status_code=502,
        )
    return "\n\n".join(chunks)


# ---------------------------------------------------------------------------
# Generate (LLM)
# ---------------------------------------------------------------------------


def build_messages(
    *, site_markdown: str, brief: str, framework: str, persona: str
) -> list[ChatMessage]:
    """Construct the system+user messages asking for a strict-JSON playbook draft."""
    objection_types = ", ".join(sorted(ALL_OBJECTION_TYPES))
    system = (
        "You are a senior SDR enablement strategist. From a company's website and a "
        "short brief, you draft the content for an outbound-calling 'playbook' that an "
        "AI voice agent will use to qualify leads and book meetings.\n\n"
        f"The qualification framework is {framework}. Tailor the qualification fields to "
        f"that framework (e.g. BANT → budget, authority, need, timeline).\n\n"
        "Return ONE JSON object and NOTHING else (no markdown, no code fences). Keys:\n"
        "  name: short playbook name (e.g. '<Company> – Discovery Outreach')\n"
        "  agent_name: a natural first name for the AI caller\n"
        "  opening_line: the agent's first spoken line (1-2 sentences, warm, names the company)\n"
        "  default_objective: the call's goal in one sentence (from the brief)\n"
        "  company_name: the company's name\n"
        "  company_intro: one-sentence company background the agent can draw on when "
        "explaining who it represents (used as context, not spoken as the opening line)\n"
        "  company_description: 2-3 sentence factual description of what they do\n"
        "  value_proposition: the core value prop in 1-2 sentences\n"
        "  fields: 4-6 qualification fields, each {key (snake_case slug), display_name, "
        "description (what the agent is trying to learn), weight (1-5 importance), "
        "required (true/false)}\n"
        "  objections: 3-5 likely objections, each {objection_type, objection_trigger "
        "(a phrase a lead might say), objection_response (how the agent responds), "
        "fallback_response (a softer follow-up)}\n"
        f"objection_type MUST be exactly one of: {objection_types}. Use 'custom' only if "
        "none fit.\n"
        "Ground every claim in the website content — do not invent products, prices, or "
        "credentials that are not present."
    )
    user = (
        f"BRIEF (operator's goal for this campaign):\n{brief}\n\n"
        f"WEBSITE CONTENT (scraped):\n{site_markdown}"
    )
    return [
        ChatMessage(role=MessageRole.SYSTEM, content=system),
        ChatMessage(role=MessageRole.USER, content=user),
    ]


def _strip_json_fences(text: str) -> str:
    """Tolerate a model that wraps JSON in ```json fences despite instructions."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.split("\n", 1)[1] if "\n" in stripped else stripped
        if stripped.endswith("```"):
            stripped = stripped[:-3]
        if stripped.lstrip().startswith("json"):
            stripped = stripped.lstrip()[4:]
    return stripped.strip()


def parse_playbook(
    llm_text: str,
    *,
    framework: str,
    persona: str,
    agent_name: str | None,
) -> CreatePlaybookInput:
    """Parse the LLM JSON, inject caller-controlled fields, validate against schema.

    Raises :class:`PlaybookGenerationError` on bad JSON or schema-validation failure.
    """
    cleaned = _strip_json_fences(llm_text)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise PlaybookGenerationError(
            f"The model did not return valid JSON: {exc}"
        ) from exc
    if not isinstance(data, dict):
        raise PlaybookGenerationError("The model's JSON was not an object.")

    # Caller controls framework/persona; agent_name overrides the model only when given.
    data["framework"] = framework
    data["persona_name"] = persona
    if agent_name:
        data["agent_name"] = agent_name

    try:
        return CreatePlaybookInput.model_validate(data)
    except Exception as exc:  # pydantic ValidationError -> caller-facing message
        raise PlaybookGenerationError(
            f"Generated playbook failed validation: {exc}"
        ) from exc


async def generate_playbook_draft(
    *,
    url: str,
    brief: str,
    framework: str = DEFAULT_FRAMEWORK,
    persona: str = DEFAULT_PERSONA,
    agent_name: str | None = None,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> CreatePlaybookInput:
    """End-to-end: fetch the site, generate a draft, validate it. Pure (no persistence)."""
    if not getattr(settings, "OPENAI_API_KEY", None):
        raise PlaybookGenerationError(
            "Content generation is not configured (OPENAI_API_KEY missing).",
            status_code=503,
        )

    site_markdown = await fetch_site(url, max_pages)
    log.info("playbook.generator.fetched", url=url, chars=len(site_markdown))

    client = OpenAIClient()
    messages = build_messages(
        site_markdown=site_markdown, brief=brief, framework=framework, persona=persona
    )
    result = await client.complete(messages=messages, temperature=0.4, max_tokens=2000)
    log.info("playbook.generator.completed", url=url)

    return parse_playbook(
        result.text, framework=framework, persona=persona, agent_name=agent_name
    )
