# Spec — Playbook content generator (CLI)

**Status:** Draft for implementation — 2026-06-23
**Working branch:** `feat/playbook-generator` (base: `main`)

## 1. Goal
A standalone CLI that turns a company website + a short brief into **playbook field
content** an operator copies into the playbook UI. It does NOT auto-create the
playbook (output is copy-paste text). Requested by the client who wants quick
playbooks for new prospects (e.g. kiaoradigital.co.uk).

## 2. Inputs
- `--url` (required): company website.
- `--brief` (required): free-text goal/instruction (e.g. "book a 15-min discovery
  call for their ChatGPT-marketing services; UK SMB targets"). Steers objective/
  persona tone/objections.
- `--framework` (optional, default `BANT`; or `MEDDICC`).
- `--persona` (optional, default `outbound_sdr`).
- `--agent-name` (optional; if omitted the model proposes one).
- `--max-pages` (optional, default 5).

## 3. Flow
1. **Fetch** — scrape the homepage + a few same-domain pages via Firecrawl, WITHOUT
   persisting to the knowledge base. Use `CrawlerService`'s non-persisting scrape
   (`crawl_pages_parallel`, which returns `CrawlPageContent` and does not store) —
   not `crawl_website` (which writes knowledge documents). Discover a few key URLs
   (homepage + about/services/contact if present) via the Firecrawl `map`/link
   discovery; fall back to homepage-only. Concatenate the pages' markdown (capped
   to a sane token budget).
2. **Generate** — one `OpenAIClient` completion: system+brief+site-markdown → a
   JSON object with the playbook fields (see §4). Ask for strict JSON.
3. **Validate** — load the JSON into the real `CreatePlaybookInput` pydantic model
   so the output obeys the UI's own rules (field lengths; qualification `key`
   slugified; `objection_type` ∈ `ALL_OBJECTION_TYPES`). On validation error, print
   the error clearly and exit non-zero (re-run / tweak the brief).
4. **Print** — labeled field-by-field sections (see §5) for copy-paste, plus a note
   to pick a voice in the UI.

## 4. Generated fields (full playbook)
From `CreatePlaybookInput`: `name`, `framework`, `persona_name`, `agent_name`,
`opening_line`, `default_objective`, `company_name`, `company_intro`,
`company_description`, `value_proposition`, `fields` (4–6 qualification fields:
`key`/`display_name`/`description`/`weight`/`required`), `objections` (3–5:
`objection_type`/`objection_trigger`/`objection_response`/`fallback_response`).
NOT generated: `system_prompt` (working playbooks leave it empty; persona + fields
drive the prompt), voice_* (operator picks a voice in the UI), branches.

## 5. Output format (labeled, copy-paste)
Plain-text sections, one per UI field, e.g.:
```
=== NAME ===               <value>
=== FRAMEWORK ===          BANT
=== AGENT NAME ===         <value>
=== COMPANY NAME ===       ...
=== COMPANY INTRO ===      ...
=== COMPANY DESCRIPTION === ...
=== VALUE PROPOSITION ===  ...
=== OPENING LINE ===       ...
=== OBJECTIVE ===          ...
=== QUALIFICATION FIELDS ===
  1. <Display Name> (key: <slug>, weight: N, required: yes/no)
     <description>
=== OBJECTIONS ===
  - type: <type> | trigger: "<...>"
    response: <...>
=== NOTE === Pick a voice in the UI; review/edit before saving.
```

## 6. Placement / run
- File: `backend/scripts/generate_playbook.py` (+ `backend/scripts/__init__.py` if needed).
- Runs in the **backend venv** (needs `firecrawl-py`, OpenAI, settings) — NOT the
  agent venv. `cd backend && python scripts/generate_playbook.py --url … --brief "…"`.
- Reuses `CrawlerService`, `OpenAIClient`, `CreatePlaybookInput`, `ALL_OBJECTION_TYPES`.
  No new dependencies.

## 7. Error handling (rule 4/7)
- Required keys (`OPENAI_API_KEY`, `FIRECRAWL_API_KEY`) missing → fail loud at start.
- URL unreachable / crawl returns no content → clear error, exit non-zero.
- OpenAI returns non-JSON / invalid → show the raw + parse error, exit non-zero.
- Generated content fails `CreatePlaybookInput` validation → show the pydantic error.

## 8. Testing
- Unit (no network): feed a canned site-markdown + a stub LLM JSON → assert the
  validation + labeled-output formatting (field order, qualification/objection
  rendering, slug/length handling). Mock `CrawlerService` + `OpenAIClient`.
- Manual: run against kiaoradigital.co.uk on the backend env; eyeball the output.

## 9. Out of scope
Auto-creating the playbook via API; voice selection; branches; a UI button
(this is a CLI for the operator). Could be promoted to an API endpoint later.
