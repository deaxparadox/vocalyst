# Spec — Multilingual Campaign Support

**Status:** Approved for implementation — 2026-07-09
**Working branch:** `feat/REQ-009` (base: `main`)

## 1. Goal
Let a campaign declare a single operating language and have that language
drive its entire execution pipeline — voice calls today, email/LinkedIn
content authoring today, and SMS/WhatsApp/future channels without rework —
without introducing per-lead or per-conversation language complexity in this
phase.

## 2. Current state (as of 2026-07-09)
- No i18n/l10n layer exists anywhere in the codebase, frontend or backend —
  no i18next/react-intl, no locale files, no language-detection library
  (`langdetect` or similar) in `backend/requirements*.txt`.
- `Campaign` (`backend/modules/campaign/model.py`) has no content or
  language field. Campaign "content" lives in `Workflow.nodes[]` JSON
  (`subject`/`body` for EMAIL nodes, `message` for LINKEDIN nodes) and in
  `Playbook` (`system_prompt`, `opening_line`, `company_*` — `Text`/`String`
  columns, single-language plain strings).
- `Playbook.voice_language` (`backend/modules/playbook/model.py:142-144`)
  already exists as a column but is dead metadata — stored, never read at
  runtime (confirmed via grep across `modules/ai` and `modules/telephony`).
- `Campaign.playbook_id` (`model.py:57-61`) is a plain nullable FK with no
  unique constraint and no reverse relationship. Playbooks are a shared,
  reusable resource across campaigns — confirmed via
  `frontend/src/components/workflow/config/CallConfig.tsx`'s
  `useAllPlaybooks()` combobox, which lists every org playbook for any
  campaign's CALL node to attach.
- `Campaign.status` (`draft`/`scheduled`/`active`/`paused`/`completed`/
  `archived`) exists, but `campaign/service.py::update()` applies no
  status-based field locking today — every field, including `playbook_id`,
  is editable regardless of lifecycle state.
- `Execution.context` (`backend/modules/campaign/execution_model.py:27`) is
  a JSON snapshot populated once at enqueue time ("captured at enqueue time"
  per its own docstring) holding lead + playbook info, read by node handlers
  without re-querying.
- `NODE_HANDLERS` (`backend/modules/campaign/node_handlers/__init__.py`) is
  an open `dict[str, HandlerClass]` registry (`CALL`, `WAIT`, `EMAIL`,
  `LINKEDIN`, `CONDITION`, `STOP`). LinkedIn outreach is currently
  product-disabled, but its handler/service code exists and follows the
  same shape as email.
- `EmailService`/`LinkedInService` (`campaign/email_service.py`,
  `campaign/linkedin_service.py`) both render `{{token}}` placeholders
  (`firstName`, `lastName`, `company`, `jobTitle`, `email`, `phone`, `name`)
  via the same regex convention (`_TOKEN_RE`, `_TOKEN_MAP`,
  `render_template`, `validate_template`) — already language-agnostic.
- Voice pipeline hardcodes English:
  `backend/agent_service/booking_worker.py:426` and `spike_worker.py:113`
  both call Deepgram STT with `language="en"` regardless of any config.
  `backend/modules/stt/deepgram_client.py`/`streamer.py` already accept an
  arbitrary `language` parameter per call — this is a hardcoded call site,
  not a capability gap.
- `backend/modules/tts/voice_registry.py`'s curated default voices are
  English-only (`ALL_ACCENTS = (US, UK)`); the registry schema supports a
  `language` field and an override JSON, but no non-English voices are
  populated today.
- `WorkflowTemplate`'s 5 system templates
  (`campaign/template_service.py::SYSTEM_TEMPLATES`) are hardcoded English
  literals.
- `Lead` (`backend/modules/leads/model.py`) has no language/locale field —
  nothing structured exists to infer language from a lead.
- `backend/modules/ai/openai_client.py::OpenAIClient` already exists and is
  used today by `playbook/generator.py:223` to draft content from a scraped
  website — reusable for the translate-assist feature in §6.

## 3. Decisions
- **Campaign is the single source of truth for language** — not per-lead,
  not per-conversation, not per-playbook. Leads carry no language signal
  today, and per-lead/per-conversation granularity is more machinery than
  this phase needs, given no AI-reply channels exist yet.
- **Playbooks stay content-only** — no `Playbook.language` field is added.
  Because playbooks are shared/reusable across campaigns, giving them their
  own language would create a second, conflicting source of truth for the
  same concept. `campaign.language` governs the whole execution pipeline
  (STT/TTS/LLM config) whenever a CALL node runs.
  - **Accepted risk:** nothing in the schema prevents a campaign from
    attaching a playbook whose `opening_line`/`system_prompt` was authored
    in a different language than the campaign declares. `opening_line` is
    spoken **verbatim** (`session.say(opening_line)`), so a mismatch here is
    a silent content bug, not a caught error. Explicit MVP tradeoff for
    simplicity, mitigated only by operator discipline for now (see §9).
- **`campaign.language` propagates into `Execution.context` for every
  execution, regardless of node type** — not only when a CALL node is
  present. `Execution.context` is built once per execution at enqueue time,
  not per node or per channel, so one more key costs nothing extra
  structurally, and it gives every current and future handler a uniform
  `execution.context["language"]` read without re-querying the campaign.
  Only `CallNodeHandler` actually consumes it in this phase.
- **Text/async channels (EMAIL, LinkedIn today; SMS/WhatsApp broadcast
  later) treat language as an authoring-time concern only** — once
  subject/body/message is written or translated into the campaign's
  language, dispatch is language-agnostic. `EmailNodeHandler`/
  `LinkedInNodeHandler` do not read `execution.context["language"]` in this
  phase.
- **No automatic runtime/per-send translation.** Rejected because: (a)
  `{{token}}` placeholders are opaque to a translator, and gendered
  languages (French, German) can't reliably preserve grammatical agreement
  around a substituted name without review; (b) it removes the human review
  gate before compliance-sensitive outbound copy ships; (c) it requires new
  translation-cache infrastructure to avoid re-translating identical content
  on every send, for no benefit over doing it once at authoring time.
- **Authoring-time "Translate to `<language>`" assist instead** — a manual,
  human-gated action in the Email node editor (LinkedIn later) that calls an
  LLM once, populates the editable field with a draft translation, and
  requires the existing save flow. No auto-save, no translation cache
  (low-frequency, manually triggered).
- **Field-name-keyed, channel-agnostic contract for the translate-assist
  endpoint and its token-integrity validator** — designed once at the right
  module boundary so LinkedIn/SMS/WhatsApp can reuse it later without a
  redesign, at no extra cost today. No LinkedIn UI/runtime work and no
  SMS/WhatsApp scaffolding happens in this phase.
- **`campaign.language` is locked once the campaign leaves `draft`.** New
  validation logic — no existing precedent to copy, since
  `service.py::update()` currently locks nothing post-activation. Prevents
  language drift after leads have been contacted, and keeps the
  `Execution.context` snapshot from ever going stale relative to the live
  campaign.
- **Conversation-level `effective_language` is explicitly deferred.** If/when
  AI-powered reply channels are built (SMS/WhatsApp bots, AI email
  auto-reply), revisit adding a per-conversation resolved language (seeded
  from `campaign.language`, adjustable via inbound-message detection, gated
  behind an opt-in campaign flag) — natural home would be extending
  `EmailConversation` (`campaign/email_conversation_model.py`) or a unified
  `Conversation` model. Not built now.

## 4. Data model
- **`campaigns.language`** — new column, `String`, BCP-47 locale code,
  `NOT NULL` with `server_default='en'`. Validated against a small
  application-level allowlist (mirroring the `ALL_ACCENTS` pattern already
  used in `tts/voice_registry.py`) rather than a DB lookup table — no
  requirement today for a runtime-editable language list.
  - **MVP allowlist (confirmed 2026-07-09, extended 2026-07-10):** `en`,
    `fr`, `de`, `nl`, `hi` (bare language codes), `es-MX` for Spanish.
    Spanish is the one language given a region-qualified code because
    regional variants of Spanish differ enough in vocabulary and available
    ElevenLabs voices to matter; French/German/Dutch/Hindi don't have a
    comparable regional split worth tracking yet. A campaign's `language`
    value must be one of these six strings.
  - **Enforcement (confirmed 2026-07-09): hard rejection.** A campaign
    `language` value outside the allowlist fails validation with a clear
    error, both on the campaign-creation API and the wizard's language
    step — no soft/warn-and-allow mode. Chosen for a simple, predictable
    MVP; revisit if/when the allowlist grows.
- No schema changes to `Lead`, `Playbook`, `Workflow`, or `WorkflowTemplate`
  in this phase.
- **`Execution.context`** gains a `language` key, written once at the same
  enqueue-time point that already writes lead/playbook info. No migration
  needed — `context` is already a JSON column.

## 5. Execution pipeline changes
- Wherever `Execution.context` is currently assembled at enqueue
  (scheduler/dispatch path), add `language: campaign.language` to the
  snapshot dict for every execution, regardless of which node types the
  workflow contains.
- `CallNodeHandler`, and the voice workers it dispatches to
  (`backend/agent_service/booking_worker.py`, `spike_worker.py`), read
  `execution.context.get("language", "en")` instead of hardcoding `"en"`
  for Deepgram STT. The fallback default mirrors the existing "NULL means
  legacy, treat as default" pattern already documented for
  `current_node_id` in `execution_model.py`.
- `EmailNodeHandler`/`LinkedInNodeHandler` are unchanged — no read of
  `execution.context["language"]` in this phase.
- TTS voice selection should use the campaign language to inform which
  `voice_registry` entry a CALL node's playbook voice resolves to, but
  populating actual non-English ElevenLabs voice IDs into the registry's
  default/override list is content/config work, not a pipeline change —
  tracked as a rollout dependency (§8), not part of this spec's code
  changes.

## 6. Content authoring (Email now; LinkedIn/SMS/WhatsApp later)
- New endpoint, generic across channels: `POST /api/v1/ai/translate-template`
  (indicative name) — request `{fields: {<name>: <text>, ...},
  target_language}`, response `{fields: {<name>: <translated text>, ...}}`.
  Email calls it with `{subject, body}`; the same shape works for
  LinkedIn's `{message}` or a future SMS body without a channel-specific
  endpoint.
- The backend translation call reuses the existing `OpenAIClient`
  (`modules/ai/openai_client.py`) — the same client `playbook/generator.py`
  already uses. No new provider integration.
- The prompt sent to the LLM explicitly lists the known token vocabulary
  (`EmailService._TOKEN_MAP` / the frontend `VARIABLES` list) and instructs
  the model to preserve tokens verbatim.
- A shared, importable token-integrity validator (not a private
  `EmailService` method) compares the token set in the input against the
  token set in the translated output; the frontend surfaces a warning if
  anything was dropped, renamed, or malformed (e.g. `{{ firstName }}` vs
  `{{firstName}}`) before the user saves.
- Frontend: a standalone "Translate to `<language name>`" button component,
  taking `{fields, targetLanguage, onTranslated}`, wired into
  `EmailConfig.tsx` in this phase. It populates the subject/body fields with
  the draft translation (no auto-save), shows a loading state during the
  LLM call, and offers a one-click "undo" (in-memory previous value, not
  persisted history) to restore the pre-translation draft.
- `LinkedinConfig.tsx` is not touched in this phase. Wiring the same shared
  component in later is additive, not a redesign, because of the
  channel-agnostic contract above.

## 7. Campaign lifecycle
- `language` becomes a required field on campaign creation (the campaign
  wizard gets a language-selection step).
- `campaign/service.py::update()` gains a new, narrowly-scoped check:
  reject changes to `language` once `campaign.status != "draft"`. This is a
  new validation pattern for this codebase — no field is currently locked
  post-activation — scoped only to `language`, not a general field-locking
  framework.

## 8. Rollout
- Alembic migration: add `campaigns.language`
  (`String`, `NOT NULL`, `server_default='en'`) — backfills all existing
  campaigns to English, preserving current behavior.
- Additive only for `Execution.context`: no existing key changes meaning;
  `language` is a new, additive key in the JSON blob.
- **Resolved 2026-07-10:** non-English ElevenLabs voice IDs are sourced and
  populated into `voice_registry.py` — 4 voices (2 male, 2 female) per
  non-English language (`fr`, `de`, `nl`, `es-MX`, `hi`), 20 total, discovered
  via `backend/scripts/discover_multilingual_voices.py` and each verified
  with a real `text_to_speech.convert()` call before being added. See §10.
- Dependency, not blocking: system templates
  (`template_service.py::SYSTEM_TEMPLATES`) remain English-only; a
  non-English campaign starting "from template" needs the authoring-time
  translate-assist run manually against the imported template content, or a
  future translated template set — no automatic translation of templates is
  planned.

## 9. Explicitly out of scope for this phase
- Per-lead or per-conversation language fields.
- `Playbook.language` field or any playbook/campaign language-matching
  validation — accepted as a known content risk (§3), not solved by schema.
  **Superseded by §11**: a hybrid default/override voice architecture was
  designed and implemented that gives campaigns their own optional voice
  configuration, closing this gap without adding a `Playbook.language`
  field.
- Automatic runtime/per-send translation of any kind.
- LinkedIn UI/runtime changes (stays product-disabled).
- SMS/WhatsApp node types, handlers, or schema.
- Language-detection/mismatch warnings at authoring time (no
  `langdetect`-equivalent installed) — a reasonable future safety net, not
  built now.
- Frontend application UI translation (i18next or similar) — a separate,
  larger effort from campaign content language.

## 10. Adding a language (process + Hindi addition log, 2026-07-10)

Adding a new supported language to this architecture requires no schema
migration and touches a small, fixed set of files — confirmed by actually
doing it for Hindi:

- `backend/modules/campaign/model.py`: add a `CAMPAIGN_LANGUAGE_*` constant
  and include it in `ALL_CAMPAIGN_LANGUAGES`. This is the single source of
  truth the schema validator (`campaign/schema.py`) reads from — no
  additional backend validation code needed.
- `frontend/src/types/campaign.ts`: add the code to the `CampaignLanguage`
  union and the `CAMPAIGN_LANGUAGES` display array. Both the campaign
  wizard's language step and the edit dialog's dropdown render from this
  array dynamically, so no further UI code changes are needed for those.
- `frontend/src/components/campaign/CreateCampaignDialog.tsx`: the one spot
  the allowlist is duplicated as a zod enum for form validation — update it
  alongside the type above.
- `backend/modules/tts/voice_registry.py`: add curated `RegistryVoice`
  entries for the new language (see below).
- No Alembic migration — `campaigns.language` is a plain `String(10)`
  column with an application-level allowlist, not a DB enum/constraint.
- No changes needed to `campaign/service.py`, `worker.py`,
  `call_apply.py`, `booking_worker.py`, the `/ai/translate-template`
  endpoint, or any frontend node-config component — all of that plumbing
  treats `language` as an opaque string, by design (see §3).

### Hindi (`hi`) — verification findings

Before adding `hi` to the allowlist, all three providers were verified live
against the existing API keys already in `backend/.env` — no new keys,
subscriptions, or model changes required:

- **Deepgram STT** — confirmed with the production model (`nova-3`,
  `config/settings.py`). Round-tripped real Hindi TTS audio through
  Deepgram's `/v1/listen` with `language=hi` and got an accurate Devanagari
  transcript, including correctly leaving a code-switched English word
  ("call") in Latin script — common in Indian business speech and handled
  gracefully rather than mis-transcribed.
- **OpenAI** — confirmed via a real translate-assist-style call; produced
  fluent Devanagari output with `{{firstName}}`/`{{company}}` tokens
  preserved exactly.
- **ElevenLabs TTS** — confirmed `hi` is supported on `eleven_turbo_v2_5`,
  the low-latency model `booking_worker.py` already uses in production (not
  only the general-purpose multilingual model) — so no TTS model swap is
  needed for Hindi calls. Verified via `voices.get_shared` discovery
  (locale `hi-IN`) plus a real synthesis call per shortlisted voice.
- **Content-authoring script consideration (open, non-blocking):** Hindi is
  conventionally written in Devanagari script, which is what the verified
  OpenAI output above uses. Indian business text (SMS/WhatsApp/email) is
  also commonly written in Romanized Hindi ("Hinglish"). This phase defaults
  Hindi campaign content to Devanagari (matching what GPT produces
  natively); Romanized Hindi as a distinct, selectable option was
  deliberately not added — it would need its own allowlist entry (e.g. a
  `hi-Latn`-style code) and is deferred until there's a concrete need for
  it as a separate campaign-language choice.

Same caveat applies here as for the other four languages: ElevenLabs'
`locale`-filtered voice search can surface voices verified-capable in a
language whose *native* accent is something else entirely (e.g. a
Malayalam-native voice turned up in the `hi` search) — those were filtered
out of the shortlist in favor of voices native to Hindi.

## 11. Voice configuration architecture (designed 2026-07-10, implemented 2026-07-10)

### The gap this closed
Before this section was implemented, `campaign.language` only reached
Deepgram STT (§5). TTS voice selection was entirely driven by
`Playbook.voice_id`/`voice_provider`/`voice_gender`/`voice_accent`,
independent of `campaign.language` — so a French campaign could silently
end up using an attached playbook's English (US) voice, with nothing in
the system detecting or preventing it (the accepted risk noted in §3/§9).
Investigation also
surfaced a related, more serious gap: **the LLM's response language is not
wired to `campaign.language` at all** — `modules/ai/prompts.py` has zero
language-awareness, so even correct STT transcription doesn't guarantee
the model replies in the campaign's declared language. Fixing that (thread
`language` into `render_system_prompt`'s context) is a prerequisite
alongside this voice work, not a nice-to-have.

### Why voice config can't simply move to Campaign
Playbooks are used to place or receive calls **with no campaign
involved at all**, confirmed by direct investigation:
- `POST /telephony/calls` (`InitiateCallRequest`,
  `telephony/schema.py:39-44`) has `campaign_id` and `playbook_id` as
  fully independent optional fields; `initiate_outbound` never requires a
  campaign and resolves `effective_voice_id` straight from the playbook
  when only `playbook_id` is given.
- `POST /ai/converse` (`ConverseRequest`, `ai/schema.py`) has no
  `campaign_id` field whatsoever. `frontend/src/pages/Calls.tsx` is a real,
  reachable manual test/dial UI built on this endpoint — playbook only.
- `frontend/src/components/playbooks/VoiceSettings.tsx` has a working
  standalone "Preview voice" button — pure TTS synthesis of the playbook's
  configured voice, no campaign required.
- Inbound calls (`telephony/service.py::handle_inbound_voice`, lines
  ~1396-1476) bypass **both** Playbook and Campaign today, using
  `settings.AI_DEFAULT_PERSONA`/`ELEVENLABS_VOICE_ID` env-var defaults — a
  separate, pre-existing gap this work does not fix.

Moving voice config entirely off `Playbook` and onto `Campaign` would
break all of the standalone paths above. A pure "campaign owns it" design
was rejected for this reason.

### Decision: hybrid default + override, mirroring an existing pattern
`Playbook` keeps its voice fields as the **default**, used by every
standalone path unchanged. `Campaign` gains the same five fields as an
**optional override**, used only when a campaign actually sets them. This
is not a novel shape for this codebase — it's the same structure already
in production for outbound email sending (an org-level default sender,
resolved via `EmailRoutingService`, with `Campaign.email_account_id` as an
optional per-campaign override).

- **Resolution order at call time:** campaign override (if set) → playbook
  default → country-based voice resolution (`VoiceResolver`, only fires
  when no voice is set at all) → env-var default. This slots into
  `telephony/service.py::initiate_outbound` right after the existing
  playbook-voice resolution block (`effective_voice_id = playbook_runtime.
  voice_id`, ~line 253) and before the `COUNTRY_BASED_VOICE_ENABLED` check
  (~line 299), which already only fires `if not effective_voice_id` — so
  the fallback ordering falls out of existing code shape, not new logic.
- **Where the campaign override gets resolved:** a new small helper
  parallel to the existing `_resolve_voicemail_settings(campaign_id=...)`
  (`telephony/service.py:981-1030`), which already does a live
  `db.get(Campaign, campaign_id)` lookup mid-flow given just a
  `campaign_id` — same precedent, same shape, for voice instead of
  voicemail config.

### Data model (implemented — migration `b4c5d6e7f8a9`)
- Added to `Campaign` (all nullable — `NULL` means "no override, inherit
  playbook default"): `voice_provider`, `voice_id`, `voice_name`,
  `voice_gender`, `voice_accent`. Same names, same validation vocabulary
  (`SUPPORTED_VOICE_PROVIDERS`, `ALL_GENDERS` from `voice_registry.py`;
  `voice_accent` deliberately unvalidated, same as `Playbook`'s) as the
  existing `Playbook` columns — no new vocabulary.
- No changes to `Playbook` — it keeps exactly what it had before.
- Campaign voice fields get the same post-draft lock as `campaign.language`
  (§7) — same rationale (avoid drift after leads have been contacted), same
  code path in `campaign/service.py::update()`.

### API changes (implemented)
- `CreateCampaign`/`UpdateCampaign`/`CampaignOut` (`campaign/schema.py`)
  gained the five optional fields, validated against the existing
  `voice_registry.py` vocab.
- `initiate_outbound` (`telephony/service.py`) gained the resolution step
  described above, plus a new `_fetch_campaign_voice_override(campaign_id)`
  static helper mirroring `_fetch_campaign_voicemail_config` — additive, no
  signature changes for existing callers.
- `GET /tts/voice-registry` is unchanged — already the shared catalog both
  `Playbook` and `Campaign` read from.
- Also implemented alongside (the prerequisite noted above): `ai/prompts.
  py::render_system_prompt` gained an optional `language` parameter — a
  no-op for every existing caller (omitted, or `"en"`), and appends an
  explicit "respond only in `<language>`" instruction after the guardrails
  otherwise. `booking_worker.py` now passes `meta.get("language", "en")`.

### Migration strategy (executed)
Additive-only migration, nullable columns, **no backfill** — deliberately
did not copy each campaign's currently-attached playbook's voice down onto
the campaign at migration time, since that would have silently flipped
every existing campaign into "override mode" and defeated the meaning of
`NULL` as "inherit." Rollout order followed as planned: (1) migration +
schema/validation, (2) the `initiate_outbound` resolution step (shipped
without a feature flag — a no-op until a campaign explicitly sets an
override), (3) frontend UI (§12). **Not yet done**: the two-tier mismatch
warning (campaign-vs-its-own-override first if set, else campaign-vs-
playbook-default) — still a good follow-up, not blocking.

### Future scalability note
The inbound-call gap above is untouched by this design and arguably gets
more confusing once there are three possible voice sources (campaign
override, playbook default, inbound env-var default) instead of two —
worth a dedicated pass later, out of scope here.

### Revision 2026-07-10: fixed runtime propagation (override was resolved but never reached the TTS call)

**Bug**: a campaign voice override was correctly persisted, correctly
resolved into `effective_voice_id` inside `initiate_outbound`, and
correctly played back by `POST /tts/voice-preview` — but the live
booking-worker call still spoke with the playbook's default voice. Root
cause was three separate breaks along the dispatch path, none of which
the resolution logic above touched:

1. `initiate_outbound`'s `dispatch_meta` (the JSON handed to
   `dispatch_agent` when `LIVEKIT_AGENT_WORKER_ENABLED=true`, which
   **is** the deployed value per `.env`) never included `voice_id`/
   `voice_name`/`voice_provider` as keys — only the embedded
   `CallAgentRunner` path (the code-default, non-deployed path) received
   them, as direct constructor kwargs.
2. `booking_worker.py::entrypoint` derives its TTS `voice_id` from
   `PlaybookRuntimeConfig.from_meta(...)` reconstructed from the
   Redis-cached playbook snapshot (`runtime.voice_id`) — the playbook's
   own default, never the campaign override.
3. `/tts/voice-preview` never had any campaign/playbook awareness at
   all — it synthesizes whatever `voice_id` the client sends, byte for
   byte. This is *why* preview "worked": it was a fully independent path
   that never touched the broken chain, not evidence the chain was
   intact.

**Fix** (`telephony/service.py`, `booking_worker.py`, `tts/router.py`,
`tts/schema.py`, `services/tts.ts`, `CampaignVoicePicker.tsx`,
`CreateCampaignDialog.tsx` — no architecture change, same resolution
precedence as §11):

- `dispatch_meta` now carries the already-resolved `effective_voice_id`/
  `effective_voice_name`/`effective_voice_provider` as explicit top-level
  keys (mirroring how `opening_line`/`persona`/`framework` are already
  passed).
- `booking_worker.py` now prefers `meta.get("voice_id")` over
  `runtime.voice_id`, falling back to `runtime.voice_id` when `meta` has
  none (keeps `console`/`TEST_*`-env dispatches working unchanged) and to
  `ELEVEN_VOICE_ID` when neither is set. Same precedence in the
  no-playbook fallback branch.
- Added `TelephonyService.resolve_effective_voice(campaign_id=...)` — a
  classmethod that returns the campaign's override if set, else its
  playbook's own voice, else `None` — built on the existing
  `_fetch_campaign_voice_override` helper (extended to also return
  `playbook_id`) plus a new `_fetch_playbook_voice(playbook_id)` helper.
  This is the exact precedence `initiate_outbound` uses, exposed so other
  callers can't drift from it.
- `VoicePreviewRequest` gained an optional `campaign_id`. When set,
  `POST /tts/voice-preview` calls `resolve_effective_voice` and previews
  *that* instead of the client-sent `voice_id`/`provider` — so preview and
  the live call resolve through the same code path and cannot diverge
  again.
- Frontend: `CampaignVoicePicker` gained an optional `campaignId` prop,
  used only in "default" (playbook-inherited) mode — sending
  `campaign_id` lets the server resolve it authoritatively instead of
  trusting the client-fetched `playbookVoice` snapshot. In "override"
  mode the picker still sends `voice_id`/`provider` directly, since that
  may be an unsaved, in-progress selection the server has no record of
  yet. `CreateCampaignDialog.tsx` passes `campaign?.id`; the wizard's
  `ScheduleStep.tsx` **cannot** — the campaign doesn't exist yet during
  creation — so wizard previews remain client-resolved only. This is a
  known, accepted gap: full preview/live parity only holds once a
  campaign has an id (i.e. the edit dialog), not mid-creation in the
  wizard.
- Verified end-to-end against real DB rows (not just unit fakes):
  `resolve_effective_voice` exercised against a campaign with a real
  voice override, a campaign whose playbook has its own voice and no
  override, and a campaign with neither — all three resolved correctly.
  Added `tests/api/test_voice_preview_campaign_e2e.py`, three real HTTP
  requests through auth + campaign creation + `/tts/voice-preview`
  (TTS synth mocked, no real ElevenLabs calls) proving the same three
  cases through the actual endpoint.

## 12. Campaign voice-picker UX (designed 2026-07-10, implemented 2026-07-10)

The campaign-side voice picker (`frontend/src/components/campaigns/
CampaignVoicePicker.tsx`, wired into both the wizard's `CampaignDetailsStep.
tsx` and `CreateCampaignDialog.tsx`) follows a **Language → Gender →
Voice** cascade:

- **Language** is already fixed by `campaign.language` (§4) — not a
  separate choice in this picker.
- **Gender** (Male/Female) is the first real dropdown.
- **Voice** filters to the (language, gender) pair, using
  `GET /tts/voice-registry`'s existing per-voice `language` field — no new
  endpoint or query param needed; the full registry (36 entries today) is
  small enough to filter client-side, matching how `VoiceSettings.tsx`
  already fetches the whole list once.
- **No separate Accent dropdown.** Accent variety is thin for the 5 newer
  languages (mostly "standard," with French's "parisian" as the one
  exception) — a third cascade level would be nearly empty for those.
  Accent is instead shown as part of each voice option's label (e.g.
  "Adam (UK)" vs. "Arthur (US)", "Marine (Parisian)" vs. "Stella
  (Standard)"), preserving the signal without an awkward extra step.
  Note English is the outlier here with real accent diversity (7 male /
  8 male+female voices across US/UK/AU, vs. 2+2 for the newer languages) —
  the label-based approach handles both cases without special-casing
  English.
- **Reset-on-change:** changing either Gender or Language must clear an
  already-selected `voice_id` if it no longer matches the new filtered
  list, rather than silently saving a stale, mismatched voice — Gender and
  Language are independent filters over the same voice list, so either
  changing invalidates the current pick.
- **Preview button**, reusing the existing mechanism as-is:
  `previewVoice({ voice_id, provider, text })`
  (`frontend/src/services/tts.ts:41`) already takes `text` as a free
  parameter with no backend constraint. `VoiceSettings.tsx`'s current
  `PREVIEW_TEXT` is a single hardcoded English sentence — reusing it
  verbatim for a French/Hindi voice would preview an English sentence
  spoken by that voice, not how it'll actually sound in the campaign's
  real language. Needs a small per-language preview-phrase map (same
  shape as the `TEST_TEXT` dict used during the Hindi/multilingual
  verification work) keyed by `campaign.language`, feeding the same
  `previewVoice()` call — no backend change required.
- **Component structure:** a new shared component (e.g.
  `CampaignVoicePicker.tsx`), structurally parallel to `VoiceSettings.tsx`
  but keyed by language instead of accent-first, used by both the campaign
  wizard and the edit dialog — same "build once, reuse" pattern already
  used for `TranslateAssistButton.tsx`.
- **Empty-state handling:** every language has full gender coverage today,
  so this won't currently trigger, but the Voice dropdown should show a
  clear empty state (not a silently-empty list) if a future language is
  ever added without full gender parity.

### Revision 2026-07-10: explicit Default/Override toggle

The first implementation represented "no override" implicitly (an empty
Voice dropdown defaulting to "Use playbook default"), with no visible
comparison against what the playbook's actual default voice was. Revised
to an explicit two-button toggle — **"Use Playbook Default Voice"** vs.
**"Override Voice Settings"** — backed by the same underlying data (still
`voice_id == null` means default, same backend, no resolution-logic
change):

- **Default mode** fetches the attached playbook's own voice fields
  (`getPlaybook(playbookId)`, already returns `voice_name`/`voice_gender`/
  `voice_accent`) and displays them read-only, e.g. "Playbook default:
  Brian (Male, US)" — instead of only naming the concept. Switching to
  this mode explicitly clears any campaign override (`voice_id: null`,
  etc.) rather than just hiding the picker while stale values remain set.
- **Override mode** shows the same Language → Gender → Voice cascade as
  before.
- **Preview** now reflects whichever voice is actually in effect for the
  current mode — the playbook's `voice_id` in Default mode, the campaign's
  own `voice_id` in Override mode — not just the campaign's override.
- **Resolved 2026-07-10 (moved, not just documented):** the wizard's voice
  picker sat in Step 1 (Details), but `playbook_id` isn't determined until
  Step 3 (Workflow), inferred from the CALL node's config. Moved the whole
  Voice Configuration section from Step 1 to Step 4 (Schedule) — the
  earliest point in the wizard where the workflow (and therefore the
  playbook) has already been configured, so Default mode can show the
  playbook's real voice instead of a placeholder. `inferCampaignPlaybookId`
  moved from a private helper in `CampaignWizard.tsx` to an exported one in
  `wizard/types.ts`, since both the wizard's submit payload and
  `ScheduleStep.tsx` (via `useMemo(() => inferCampaignPlaybookId(draft.
  workflow_nodes), [draft.workflow_nodes])`) now need it. Kept the wizard
  at 5 steps rather than inserting a dedicated 6th "Voice" step — Step 4's
  intro text now mentions voice alongside schedule/business-hours.
  `CreateCampaignDialog.tsx` was left as-is; it already had no such gap
  since `playbook_id` is selected in the same form as voice configuration.
