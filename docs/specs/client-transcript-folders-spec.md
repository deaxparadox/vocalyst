# Spec — Client-Specific Transcript Folders

**Status:** Proposed — 2026-07-08
**Working branch:** TBD (base: `feat/REQ-009`)

## 1. Goal
Make AI call transcripts attributable to the same client `Folder` their
originating campaign belongs to, so an agency managing multiple clients can
see "Acme Corp"'s transcripts alongside its lead lists, campaigns, and
playbooks instead of only in a single flat, folder-blind Transcripts page.
This extends the existing folders feature
(`docs/specs/lead-list-campaign-folders-spec.md`) rather than replacing it —
transcripts become a fourth thing a folder can show, not a new grouping
mechanism.

## 2. Current state (as of 2026-07-08)
- `Folder` (`backend/modules/folders/model.py:49-73`) already groups
  `LeadList`, `Campaign`, and `Playbook` via a `folder_id` FK on each
  (`ondelete=SET NULL`, flat, exclusive membership). `Campaign.folder_id`
  (`backend/modules/campaign/model.py:69-76`) is the field that already ties
  a campaign to a client.
- Transcripts have no such link. `AITranscriptEntry`
  (`backend/modules/ai/model.py:67-105`) carries only `call_id` (a plain
  string, not a FK) and `organization_id` — no `campaign_id`, no
  `folder_id`. Its parent row, `AICall` (`backend/modules/ai/model.py:27-64`),
  has a real FK to `Playbook` (`playbook_id`) but nothing to `Campaign`.
- A campaign-dialed call's only recorded link to a campaign lives on a
  *third* table, `TelephonyCall` (`backend/modules/telephony/model.py:64-213`),
  whose `room_name` is kept identical in value to `AICall.call_id`/
  `AITranscriptEntry.call_id` by convention, not by a declared FK. Resolving
  "which campaign dialed this transcript" today requires a string match
  against this separate table: `AITranscriptEntry.call_id` →
  `TelephonyCall.room_name` → `TelephonyCall.campaign_id`.
- `AICall.lead_id`, despite being a real FK column
  (`backend/modules/ai/model.py:49-53`), is never actually populated —
  `AICallRepository.upsert_active` (`backend/modules/ai/repository.py:24-65`)
  has no `lead_id` parameter. Only `TelephonyCall.lead_id` (a loose column,
  no FK constraint) is populated, at call creation
  (`backend/modules/telephony/service.py:354`).
- Call creation spans two separately deployed processes: the telephony
  service (`backend/modules/telephony/service.py`) dispatches a JSON
  metadata payload — currently `org_id`, `persona`, `framework`,
  `playbook_id`, `opening_line` (lines 408-423) — to a separate LiveKit
  agent-worker process. That worker
  (`backend/agent_service/booking_worker.py:246-308`) reads the payload back
  out of `ctx.job.metadata` and is the place that actually creates the
  `AICall` row via `AIService._upsert_call_row`
  (`backend/modules/ai/service.py:405-428`).
- `POST /ai/converse` (ad-hoc, non-campaign conversations,
  `backend/modules/ai/schema.py:73-97`) never carries a campaign at all —
  these calls are structurally un-attributable to any client, same as an
  Unfiled campaign today.
- Frontend: `/transcripts` (`frontend/src/pages/Transcripts.tsx`) is a
  standalone page under the "Insights" nav group
  (`frontend/src/components/layout/Sidebar.tsx:36-40`), fetching `GET
  /ai/calls` and `GET /telephony/calls` independently and joining them
  client-side by `room_name` purely to recover a phone number for redial.
  `/folders/:folderId` (`frontend/src/pages/Folders.tsx:339-529`) renders
  exactly three sections — Lead lists, Campaigns, Playbooks
  (`getFolderContents`) — with no transcript rollup and no link in either
  direction between the two pages.

## 3. Decisions
- **Store `campaign_id`, not `folder_id`, on the call.** `AICall` gets a new
  `campaign_id` FK to `Campaign`; folder is always resolved live via
  `Campaign.folder_id`, never stored redundantly on the call or transcript.
  Storing `folder_id` directly would require copying it at call-creation
  time and re-copying it across every historical call whenever a campaign
  is refiled — an O(calls-in-campaign) write fanout on every reassignment.
  Storing `campaign_id` keeps reassignment an O(1) update to `Campaign`,
  with every call's folder following automatically on next read.
- **The column lives on `AICall`, not `AITranscriptEntry`.** Transcript rows
  are 1:N children of one call; every transcript-fetching code path already
  loads the parent `AICall` row first (`backend/modules/ai/router.py:197-205`
  does this for org-scoping today), so folder resolution costs nothing extra
  by living one level up instead of being duplicated onto every turn.
- **Folder membership tracks the campaign's *current* folder, not a
  snapshot at call time.** Moving "Acme Outbound" from one folder to another
  retroactively moves its historical transcripts too, matching how
  `Campaign`/`LeadList`/`Playbook` folder membership already behaves — it's
  a live label, not a frozen record. If a frozen-at-call-time semantic is
  wanted later, that's a separate, explicit decision (and reintroduces the
  write-fanout cost this design avoids).
- **`AICall.campaign_id` is authoritative for folder display**, even though
  `TelephonyCall.campaign_id` also exists and could theoretically disagree
  with it after a dispatch-metadata bug. Any folder-resolution query reads
  from `AICall`, never falls back to `TelephonyCall`, so there is exactly
  one code path to reason about.
- **Ad-hoc `/ai/converse` calls stay Unfiled — no special-casing.** With
  `campaign_id` nullable, these calls simply resolve to no folder, the same
  way an unfiled campaign or lead list behaves today. No new "unattributable
  call" concept is introduced.
- **Access control reuses `FolderService.resolve_visible_folder_ids`
  (`backend/modules/folders/service.py:42-52`) as-is.** Transcript
  visibility within a folder is governed by the same folder-membership rule
  already applied to lead lists/campaigns/playbooks — no separate
  permission model for transcripts.
- **Historical backfill is best-effort, not a launch blocker.** Existing
  `AICall` rows can be backfilled by matching `call_id` against
  `TelephonyCall.room_name` and copying `campaign_id`, but only where the
  `TelephonyCall` row hasn't already been purged under retention. Calls
  where it has are accepted as permanently Unfiled rather than gating the
  feature on 100% historical coverage.

## 4. Data model
- **`AICall.campaign_id`** — nullable FK to `campaigns.id`,
  `ondelete=SET NULL`, indexed. Same shape as the existing
  `AICall.playbook_id`. No other table changes.
- **Folder resolution path** (read-time join, nothing new stored beyond the
  one column above):
  `AITranscriptEntry.call_id` → (string match, unchanged) →
  `AICall.call_id` → `AICall.campaign_id` (new FK) →
  `Campaign.folder_id` (existing FK) → `Folder`.
- This removes the current dependency on `TelephonyCall` for folder
  resolution entirely — the join collapses from two string-matched hops to
  one string match plus two real FK hops, both already indexed
  (`Campaign.folder_id` is indexed today; the new `AICall.campaign_id` would
  be indexed the same way).

## 5. API additions
- **`backend/modules/ai/model.py`** — add `campaign_id` to `AICall`.
- **`backend/modules/ai/repository.py`** — `AICallRepository.upsert_active`
  gains a `campaign_id` parameter, set on insert and updated if provided
  (mirrors existing `playbook_id` handling).
- **`backend/modules/ai/service.py`** — `_upsert_call_row` threads
  `campaign_id` through to the repository call.
- **`backend/modules/telephony/service.py`** — the `dispatch_meta` payload
  (lines 408-423) gains a `campaign_id` field alongside the existing
  `playbook_id`.
- **`backend/agent_service/booking_worker.py`** — parses `campaign_id` out
  of `ctx.job.metadata` (same place `playbook_id` is read at line 302) and
  passes it into call-row creation.
- **`backend/modules/folders/schema.py`** — `FolderOut` gains
  `transcript_count`; `FolderContentsResponse` gains a `transcripts` list
  alongside the existing `lead_lists`/`campaigns`/`playbooks`.
- **`backend/modules/folders/repository.py`** (`FolderContentsRepository`)
  — `counts_by_folder` and `contents` gain a query joining `campaigns` →
  `ai_calls` on `campaign_id`, filtered to the folder's campaigns.
- **`backend/modules/folders/service.py`** — `list_folders` and
  `get_contents` populate the new fields from the above; both must apply
  `resolve_visible_folder_ids` exactly as they do today, since this is new
  code alongside, not a modification of, the existing filtered queries.
- **`backend/modules/ai/schema.py`** (`CallListEntry`) — optionally gains
  `campaign_id` (and a resolved `campaign_name`) so the standalone
  Transcripts page can show the same information, consistent with how it
  already shows `playbook_name`/`lead_name`.
- All new/changed endpoints follow the existing `get_current_tenant` +
  `requires(Role...)` conventions — no new authorization pattern beyond
  reusing folder-membership visibility.

## 6. Frontend
- **`frontend/src/pages/Folders.tsx`** (`FolderDetail`) — a fourth
  `ContentSection`, "Transcripts," alongside Lead lists/Campaigns/Playbooks
  (lines 465-489 today), populated from the extended `FolderContents`.
- **`frontend/src/types/folder.ts`** — extend `Folder` with
  `transcript_count`, `FolderContents` with `transcripts:
  FolderItemSummary[]`.
- **Shared transcript detail view** — `TranscriptDetail`
  (`frontend/src/pages/Transcripts.tsx:300-600`) currently exists only
  inline inside the standalone Transcripts page. Selecting a transcript from
  inside a folder needs the same summary/turn-list/finalize/redial view;
  this component needs extracting into something both pages can render (or,
  as a smaller first step, clicking a transcript from a folder navigates to
  `/transcripts` with that call pre-selected).
- **Optional, for consistency, not required for the folder view to work** —
  surface `campaign_name` as a badge on the standalone Transcripts list and
  detail panel, mirroring how `playbook_name`/`lead_name` are shown today.

## 7. Access control & tenant isolation
There are three separate mechanisms in play here, not one chain — worth
spelling out explicitly since it's easy to conflate them.

- **Structural join chain (how a transcript reaches a folder at all):**
  `AITranscriptEntry.call_id` → `AICall.call_id` → `AICall.campaign_id`
  (new) → `Campaign.folder_id` → `Folder.id`. Neither
  `AITranscriptEntry` nor `AICall` ever references `Folder` or
  `folder_members` directly — the only path is through `Campaign`.
- **`organization_id` is not part of that join path — it's a repeated,
  independent tenant check at every table along it.** It exists on
  `AITranscriptEntry`, `AICall`, `Campaign`, and `Folder` separately, and
  each is checked redundantly rather than relied on transitively. This
  mirrors the existing belt-and-suspenders pattern in
  `FolderContentsRepository.contents()`
  (`backend/modules/folders/repository.py:172-205`), which filters by both
  `folder_id == folder_id` **and** `organization_id == organization_id` on
  `Campaign`/`LeadList`/`Playbook` even though the folder was already
  fetched scoped to that org. The new transcript query should follow the
  same convention: filter `AICall.campaign_id IN (...)` **and**
  `AICall.organization_id == organization_id`, not campaign_id alone.
- **`folder_members` attaches only at the Folder level and has no
  `organization_id` column of its own** (`backend/modules/folders/
  repository.py:80-136` — just `folder_id` + `user_id`). It has no direct
  relationship to transcripts or calls; it only ever answers "can this user
  see folder X," a decision made once and inherited by everything resolved
  through that folder (lead lists/campaigns/playbooks today, transcripts
  once this ships). It gets tenant-scoped transitively, since it's only
  ever queried against a `folder_id` already fetched within the caller's
  org.
- **Combined visibility rule for "can user X see this transcript":**
  1. *Tenant isolation* — `AITranscriptEntry.organization_id`,
     `AICall.organization_id`, `Campaign.organization_id`, and
     `Folder.organization_id` must all match the caller's org (checked
     independently at each hop, per the belt-and-suspenders pattern above).
  2. *Folder-level visibility* (`FolderService.resolve_visible_folder_ids`,
     `backend/modules/folders/service.py:42-52`) — OWNER/ADMIN bypass
     `folder_members` entirely; AGENT/MEMBER need the campaign's `folder_id`
     in `FolderMemberRepository.folder_ids_for_user(user_id)`, **or** the
     campaign must be Unfiled (`folder_id IS NULL`), which stays visible to
     everyone regardless of role, per the folders spec's resolved decision.
- **Caveat — no DB constraint ties `Campaign.organization_id` to
  `Folder.organization_id`.** A campaign can only be assigned a `folder_id`
  returned by an org-scoped `GET /folders` call, but nothing enforces that
  at the database level. This is exactly why the existing code re-checks
  `organization_id` independently instead of trusting the FK chain alone,
  and why the new transcript-folder query must do the same rather than
  relying on `campaign_id` alone to imply the correct org.

## 8. Open questions / risks to resolve before implementation
1. **Second agent-worker entrypoint.** `backend/agent_service/spike_worker.py`
   was not confirmed to read job metadata or create `AICall` rows in this
   pass — needs auditing before implementation to see whether it's a second
   path requiring the identical `campaign_id` plumbing.
2. **Embedded (non-dispatched) call path — resolved via live `pm2 list`
   check (2026-07-08).** The code default for `LIVEKIT_AGENT_WORKER_ENABLED`
   is `False` (`backend/config/settings.py:179`), and `backend/.env` (wired
   into `docker-compose.prod.yml`) sets it to `true` (`backend/.env:178`).
   `backend/ecosystem.config.cjs` — the checked-in PM2 config — only lists
   `aifficient-backend`, `aifficient-celery-worker`, and
   `aifficient-celery-beat`, with no entry for the agent worker, which left
   it unclear whether a worker process was actually deployed. A live
   `pm2 list` on the production host confirms a process named
   **`afficient-booking-agent`** is running (two instances — PM2 ids 6 and
   8, both `online`), which is almost certainly
   `backend/agent_service/booking_worker.py` given the name and no other
   candidate file surfaced in the earlier repo search. **This confirms
   `booking_worker.py` is the correct file to thread `campaign_id` through**
   — the dispatch-metadata path is real and live, not dormant.
   Two residual items worth a quick look, though neither blocks targeting
   this file:
   - The process isn't in `backend/ecosystem.config.cjs` at all, so it's
     started/managed out-of-band from the checked-in PM2 config —
     config drift between the repo and the server that's worth reconciling
     separately from this feature.
   - PM2 id 8 shows 20 restarts in a 20-hour uptime window, which could
     indicate crash-looping or just routine redeploys — worth a sanity
     check (e.g. `pm2 describe 8` / logs) before relying on this process
     for campaign attribution, independent of this spec.
   - For full certainty (not just name-matching), running
     `pm2 describe 6` (or `pm2 jlist`) on the server would show the exact
     script path and confirm it points at `booking_worker.py` specifically.
3. **Rollout ordering across two processes.** The telephony service (writes
   `campaign_id` into dispatch metadata) and the agent worker (reads it)
   are deployed independently. A window where one ships before the other
   means calls placed during that window silently fall back to Unfiled —
   needs a rollout plan (e.g. ship the worker-side read first, so it's a
   no-op until the write side ships) rather than assuming atomic deploy.
4. **Query cost at scale.** The folder → campaigns → `ai_calls` join is
   index-backed on both ends and should behave like any other indexed join,
   but if a single folder's call volume grows very large, the same
   materialized-counts approach already used for
   `FolderContentsRepository.counts_by_folder` should be revisited for the
   new transcript count.

## 9. Rollout
- Alembic migration: add nullable, indexed `campaign_id` (FK,
  `ondelete=SET NULL`) to `ai_calls`. No backfill required for correctness
  — existing rows get `campaign_id = NULL` and show as Unfiled, same as any
  other pre-existing unfiled item.
- Additive only: no existing column changes meaning, so this ships without
  touching current `AICall`/transcript read paths for calls that predate it.
- Suggested sequencing: ship the schema + repository + dispatch/worker
  plumbing first, so newly-placed calls start accumulating correct
  attribution immediately; ship the Folders API/UI surfacing second once
  there's real attributed data to show. The optional historical backfill
  script can run at any point after the migration, independent of either.
