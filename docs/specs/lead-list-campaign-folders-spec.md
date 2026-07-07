# Spec — Lead List, Campaign & Playbook Folders

**Status:** Approved for implementation — 2026-07-07
**Working branch:** TBD (base: `main`)

## 1. Goal
Give organizations a way to group their Lead Lists, Campaigns, and Playbooks
into folders — one folder per client/company they manage — so accounts with
many clients can navigate and manage everything for a given client at scale
instead of scrolling flat lists. Folder membership does not replace
`organization_id` tenant isolation; it is a grouping layer inside a single
organization.

## 2. Current state (as of 2026-07-07)
- `LeadList`, `Campaign`, and `Playbook` are all flat, org-scoped tables
  (`backend/modules/leads/model.py`, `backend/modules/campaign/model.py`,
  `backend/modules/playbook/model.py`). No Folder, Group, Category, or
  Collection concept exists anywhere in the codebase today.
- `Playbook` (`backend/modules/playbook/model.py:74`) is shaped identically
  to `LeadList`/`Campaign` for this purpose: `organization_id`-scoped, unique
  `(organization_id, name)` constraint, same `BaseModel` base — adding
  `folder_id` to it is the same pattern a third time, not a new one.
- `Campaign.lead_list_id` is a simple nullable FK (`ondelete=SET NULL`) — the
  existing precedent for optional grouping between entities.
- `Lead` ↔ `LeadList` is many-to-many via a `lead_list_memberships` join table
  (`backend/modules/leads/model.py:44-63`) — the existing precedent for
  many-to-many association in this codebase.
- Multi-tenancy is row-level: every domain table carries `organization_id`.
  User↔Organization is many-to-many via `Membership`
  (`backend/modules/auth/membership_model.py`) with roles
  OWNER/ADMIN/AGENT/MEMBER (`common/security/roles.py`). Tenant is pinned into
  the JWT at login (`backend/modules/auth/tenant.py`), not re-derived per
  request.
- Backend module layering: `router.py` → `service.py` → `repository.py` →
  `model.py` → `schema.py`. A Folder feature should be its own module,
  `backend/modules/folders/`.
- Frontend has no tree/expandable nav today. Lead Lists live in a modal
  (`frontend/src/components/leads/LeadListsDialog.tsx`); Campaigns render as a
  flat card grid (`frontend/src/pages/Campaigns.tsx`,
  `frontend/src/components/campaign/CampaignGrid.tsx`); Playbooks render as a
  flat list with an inline create flow (`frontend/src/pages/Playbooks.tsx`).

## 3. Decisions (confirmed 2026-07-07, revised 2026-07-07)
- **Nesting:** flat only for v1 — one level of folders per organization, no
  folders-within-folders. No `parent_id` needed for now. Example: `Acme Corp`,
  `Beta Inc`, `Gamma LLC` all sit as sibling folders directly under the
  organization; a folder cannot contain another folder, only lead lists,
  campaigns, and playbooks.
- **Membership:** exclusive (single-folder) — a lead list, campaign, or
  playbook belongs to at most one folder, matching how the feature was
  actually described ("a folder with all of a client's lists and campaigns
  in it" implies ownership, not tagging). Reversed from the initial
  many-to-many proposal: a folder that an item can sit in more than one of
  is a tag, not a folder, and multi-membership would have meant unioning
  ACLs across every folder an item is in just to answer "can this user see
  it" — real complexity for a case nothing in the actual requirement calls
  for. This also covers the case of a playbook meant to be reused across
  multiple clients: if that comes up, solve it explicitly then (e.g.
  duplicate the playbook per client, which the existing playbook-generator
  tool already supports doing quickly) rather than defaulting every item to
  multi-parent.
- **Access control:** per-folder — folder visibility is restricted per user,
  layered on top of existing org roles, not org-wide by default.
- **Delete behavior:** deleting a folder never deletes its contents. A
  folder is an organizational label, not an ownership boundary — the lead
  lists/campaigns/playbooks inside it are real business data (imported
  contacts, campaign execution history) that shouldn't be destroyed as a
  side effect of removing a grouping. Deleting a folder sets `folder_id`
  back to `NULL` on everything that was in it (items become Unfiled) and
  removes only the folder row itself, mirroring the `ondelete=SET NULL`
  pattern already used on `Campaign.lead_list_id`. No "folder must be empty
  first" restriction — that would just be friction on a non-destructive,
  reversible action.
- **Folder creation permission:** OWNER/ADMIN/AGENT can create folders
  (MEMBER cannot) — agencies onboard new clients often, and AGENT is
  typically the role doing that onboarding day-to-day, so requiring an
  ADMIN in the loop for every new client folder would be friction on a
  routine action. This is a simple role check on `POST /folders`
  (`requires(Role.OWNER, Role.ADMIN, Role.AGENT)`, the same pattern used
  elsewhere in the codebase) with no schema or data implications — safe to
  tighten or loosen later without a migration.

## 4. Data model
- **`folders`** — `id`, `organization_id` (FK, indexed), `name`,
  `description`, `created_by`, timestamps (via `BaseModel`). Unique on
  `(organization_id, name)`, matching `LeadList`'s existing constraint.
- **`LeadList.folder_id`** — nullable FK to `folders`, `ondelete=SET NULL`.
  Same shape as the existing `Campaign.lead_list_id` FK. No join table.
- **`Campaign.folder_id`** — nullable FK to `folders`, `ondelete=SET NULL`.
  Same pattern.
- **`Playbook.folder_id`** — nullable FK to `folders`, `ondelete=SET NULL`.
  Same pattern.
- **`folder_members`** (join table) — `folder_id`, `user_id`, optionally an
  `access_level` (viewer/editor) if finer control is needed later; otherwise
  presence = access. Mirrors the `Membership` (user↔org) pattern one level
  down (user↔folder).
  - **OWNER/ADMIN** bypass folder membership and see all folders in the org.
  - **AGENT/MEMBER** only see folders they are a member of.

## 5. API additions (module: `backend/modules/folders/`)
- `POST /folders` (OWNER/ADMIN/AGENT), `GET /folders`, `PATCH /folders/{id}`,
  `DELETE /folders/{id}` — delete un-links contents (sets their `folder_id`
  to `NULL`) rather than cascading; see delete-behavior decision above.
- `POST /lead-lists`, `POST /campaigns`, and `POST /playbooks` (create) all
  accept an optional `folder_id` in the request body, so an item can be
  filed at creation time instead of only via a later move. Omitting it
  files the item as Unfiled, same as today.
- Assigning a list/campaign/playbook to a folder reuses the existing
  `PATCH /lead-lists/{id}`, `PATCH /campaigns/{id}`, and
  `PATCH /playbooks/{id}` endpoints by adding a `folder_id` field to their
  update schemas — no new attach/detach endpoints needed, since membership
  is exclusive (setting `folder_id` is the same as "moving" the item).
- `POST /folders/{id}/members`, `DELETE /folders/{id}/members/{user_id}`
  (OWNER/ADMIN only)
- `GET /folders/{id}/contents` — aggregated lists + campaigns for a folder
- `GET /folders` and any list/campaign listing endpoint must filter by the
  caller's folder membership when role is AGENT/MEMBER — a new authorization
  pattern; everything else in the codebase today gates on org role alone, not
  a sub-org resource.
- All endpoints follow the existing `get_current_tenant` +
  `requires(Role...)` conventions.

## 6. Frontend
Membership is exclusive, so this is a "move to folder" interaction, like
moving a file:
- **Folder detail view** — opening a folder (e.g. "Acme Corp") shows its
  lead lists, campaigns, and playbooks together. This becomes the primary
  workspace for a client, and is where contextual creation (below) is
  anchored.
- Each `LeadList` / `Campaign` / `Playbook` row shows its one folder (or
  "Unfiled"), changeable via a simple select/move action from outside the
  folder view too (e.g. from the main Lead Lists / Campaigns / Playbooks
  pages).
- **Contextual creation inside a folder** — when "Create Lead List" /
  "Create Campaign" / "Create Playbook" is triggered *from within* an open
  folder's view, the create modal pre-fills `folder_id` to that folder
  automatically — no manual dropdown pick needed, matching the "create a
  file inside the folder you're looking at" mental model. The field stays
  editable in case the user wants to override it.
- **Folder field at creation (global create flows)** — the Create Lead
  List, Create Campaign, and Create Playbook modals also get an optional
  Folder dropdown when triggered from outside a folder view (e.g. from a
  top-level "New Campaign" button), defaulting to Unfiled. The dropdown
  includes a "+ New folder" option that creates the folder inline (calls
  the existing `POST /folders`, then selects it) — visible to
  OWNER/ADMIN/AGENT per the creation-permission decision above, hidden for
  MEMBER.
- **Unfiled view** — a filter showing everything with `folder_id = NULL`,
  so users have a clear punch-list of what still needs sorting rather than
  hunting through the full list. This matters most right after rollout,
  when every pre-existing list/campaign/playbook starts out unfiled.
- **Bulk assign** — checkboxes on the Lead Lists table, Campaigns grid, and
  Playbooks list, plus a "Move to folder…" bulk action, so many items can
  be filed in one action instead of one-by-one. Needed for the post-rollout
  cleanup (an org could have hundreds of pre-existing items), and remains
  the standing way to reassign folders going forward (e.g. a client is
  renamed/merged, or an item was mis-filed).
- **Delete-folder confirmation** — the delete action states the counts
  before proceeding, e.g. "This folder contains 12 lead lists, 5 campaigns,
  and 2 playbooks. Deleting the folder will not delete these — they'll
  become Unfiled." Prevents surprises in either direction (no accidental
  data loss, no false alarm about data loss that isn't actually happening).
- Ship inside the existing `LeadListsDialog.tsx`, `Campaigns.tsx`, and
  `Playbooks.tsx` first (folder filter + move action) rather than building
  a new unified "Workspace" page — validate real usage before investing in
  bigger UI. The dedicated folder detail view is the one genuinely new
  screen this feature needs.

## 7. Resolved decisions (formerly open questions)
1. **Unfiled visibility (confirmed 2026-07-07):** Unfiled items (`folder_id
   IS NULL`) remain visible to everyone in the org, including AGENT/MEMBER —
   same as today. Per-folder restriction only applies once an item is
   actually filed into a folder the user isn't a member of. This avoids a
   rollout-day regression where every existing list/campaign/playbook
   (all Unfiled immediately after migration) would vanish from AGENT/MEMBER
   views until an OWNER/ADMIN caught up on filing everything.
2. **Query cost at scale:** AGENT/MEMBER reads join through `folder_members`
   only to resolve which non-Unfiled `folder_id`s are visible (Unfiled rows
   never need the join, per decision above). Needs an index on
   `folder_members.user_id` and on `folder_id` in
   `lead_lists`/`campaigns`/`playbooks`.

## 8. Rollout
- Alembic migration: create `folders` and `folder_members`; add nullable
  `folder_id` (FK, `ondelete=SET NULL`) to `lead_lists`, `campaigns`, and
  `playbooks`. No backfill required — existing rows get `folder_id = NULL`
  and show as unfiled.
- Additive only: no existing columns change meaning, so this ships without
  touching current LeadList/Campaign/Playbook read paths for organizations
  not yet using folders.
