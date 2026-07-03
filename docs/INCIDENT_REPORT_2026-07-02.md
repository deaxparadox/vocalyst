# Incident Report — Apparent Data Loss for alex@aifficient.co (2026-07-02)

## Summary

Alex Buckley reported that all his data — leads, campaigns, lead lists, and ~20 playbooks — had disappeared from the platform while he was testing "Bug 007" on the Leads page, ~90 minutes before a scheduled demo. He described clicking the "lost" → "converted" → "qualified" → "new" status filter tabs on the Leads page immediately before noticing the loss.

**Verdict: no data was deleted.** The user's session silently started resolving to a second, nearly-empty organization he had been added to three weeks earlier, due to a tenant-resolution tie-break bug. All original data remained untouched under his real organization throughout. The issue was resolved by removing the conflicting membership row.

## Affected accounts / IDs

| Entity | ID | Notes |
|---|---|---|
| User (Alex) | `1339bcd8-6631-4a18-b226-72dd9cf97b63` | `alex@aifficient.co` |
| Real org | `8e348e1e-c79f-4176-a340-8abaf2e6fac4` | Name: `"Aifficient "` (trailing space), created 2026-06-02. Holds his actual data. |
| Test org | `65198877-ca52-4d61-84d3-7d13054b2302` | Owned by `t10@t.com` (`d4473278-9da5-4026-83a0-8ea5449e0730`). Created 2026-06-08. Near-empty. |
| Alex's real-org membership | `f7945dcd-9f0a-4615-9f5d-ee4c924520b9` | role=owner, status=active, created 2026-06-02 16:13:02 |
| Alex's test-org membership | `97103602-aa0f-4ff2-8f26-2fa840537841` | role=owner, status=active as of the incident, created 2026-06-11 16:23:11 — **removed as the fix** |

## Data verified intact (read-only COUNT queries against Postgres `aifficient` DB)

| Table | Real org (`8e348e1e…`) | Test org (`65198877…`) |
|---|---|---|
| leads | 7 | 0 |
| campaigns | 12 | 1 (draft, `"test-pacing"`) |
| lead_lists | 4 | 0 |
| playbooks | 19 | 3 (auto-seeded defaults) |

The 19-playbook count on the real org matches Alex's "about 20 playbooks" claim almost exactly. The 3 playbooks on the test org are explained by `backend/modules/playbook/router.py:28,54` (`seed_defaults_for_org`), which auto-populates default playbooks into any org that has none — this is why his Playbooks tab showed a handful of unfamiliar playbooks rather than a true empty state.

## Root cause

The backend has **no persisted "current organization"** concept. Every request re-derives it via `resolve_tenant()` (`backend/modules/auth/tenant.py:15-44`), duplicated in `/auth/me` (`backend/modules/auth/router.py:60-77`):

```
ORDER BY status_rank (ACTIVE=0, else 1), role_rank (OWNER=0, ADMIN=1, AGENT=2, MEMBER=3, else 99), created_at DESC
LIMIT 1
```

Leads, campaigns, lead lists, and playbooks all share this single resolution call — which is why all four appeared to vanish simultaneously.

Alex ended up with two memberships tied on both `status` (active) and `role` (owner), so the tiebreak fell to `created_at DESC` — the newer membership (test org, 2026-06-11) beat his real one (2026-06-02).

## Verified timeline (from `audit_logs`, cross-checked against `memberships` and `organizations` tables — timestamps match to the millisecond)

| Timestamp | Actor | Action | Detail |
|---|---|---|---|
| 2026-06-11 16:20:28 | `t10@t.com` | `MEMBER_CREATED` | Added `vikas.excel2011@gmail.com` to test org as member (unrelated false start) |
| 2026-06-11 16:22:33 | `t10@t.com` | `MEMBER_REMOVED` | Removed Vikas from test org |
| **2026-06-11 16:23:11** | `t10@t.com` | `MEMBER_CREATED` | **Added `alex@aifficient.co` (existing account) to test org as admin — this is the creation of the conflicting membership.** Because the account already existed, it was created `ACTIVE` immediately (`backend/modules/members/service.py:91-94`: existing account → `ACTIVE`, else `PENDING`). |
| 2026-06-11 16:25:18 | `t10@t.com` | `MEMBER_ROLE_UPDATED` | Alex promoted admin → owner in test org |
| **2026-06-11 16:25:32** | `t10@t.com` | `MEMBER_PASSWORD_RESET` | Triggered a password reset on Alex's account. Side effect: `MembersService.reset_password` (`backend/modules/members/service.py:221-223`) sets the **target membership's status to `PENDING`** — an unrelated/surprising coupling. This put the test-org membership to sleep. |
| *(3 weeks of dormancy — no further changes to this membership)* | | | |
| **2026-07-02 10:08:27** | Alex | `LOGIN` (full login, not a token refresh) | Login handler (`backend/modules/auth/service.py:151`) unconditionally calls `activate_pending_memberships()` (`backend/modules/auth/repository.py:73-84`), which bulk-flips **all** of a user's `PENDING` memberships to `ACTIVE` — including the forgotten test-org one. `updated_at` (`onupdate` trigger) is stamped to this exact moment. **This is the true trigger of the incident**, not anything on the Leads page. |
| 10:08:27 onward | — | — | Alex now has two `ACTIVE`+`owner` memberships. Tiebreak (`created_at DESC`) selects the test org. Every subsequent request (Leads, Campaigns, Playbooks, Lead Lists) silently serves test-org data (near-empty) instead of his real org. |
| 10:57:20, 11:00:13 | Alex | `ORG_RENAMED` → "Afficient", then "Aifficient" | Alex, unaware he was in the wrong org context, renamed what he thought was his real org. Confirmed via `organizations.updated_at` = `2026-07-02 11:00:13.328665` on the **test org** (`65198877…`) — matches to the millisecond. His real org's `updated_at` has never changed since creation, confirming it was untouched throughout. |
| *(later)* | — | Membership row `97103602…` removed | Fix applied (see below). Alex now has exactly one membership again. |

## What was NOT the cause (ruled out with evidence)

- **Leads status filter tabs** (`frontend/src/pages/Leads.tsx:338-357`): clicking "lost"/"converted"/"qualified"/"new" only calls `setStatusFilter()` (React state) → triggers a `GET /leads?status=X` + `GET /lead-lists` call. Both are read-only. No bulk update/delete code path exists anywhere in `frontend/src/services/leads.ts` or `backend/modules/leads/*` tied to these tabs. Confirmed by full trace of every reachable code path from the tab `onClick` handler.
- **Cascading deletes**: `leads`, `lead_lists`, `campaigns`, and `playbooks` all have plain `organization_id` foreign keys with **no `ON DELETE CASCADE`** (confirmed in `backend/migrations/versions/a1b2c3d4e5f6_create_leads.py:45,81` and model files). The only way to delete an org's data is the explicit, owner-only `DELETE /organization` endpoint (`backend/modules/organization/router.py:95-106`), which requires typing the exact org name to confirm and is nowhere near the Leads page.
- **"Bug 007"**: not found anywhere in this repository (no branch, commit, comment, or test references it) — must be tracked in an external issue tracker, unrelated to this incident's code path.
- **Client-supplied org id / header trust**: ruled out — no `X-Organization` header or `org_id` query param exists anywhere in the codebase; tenant is derived purely server-side from the JWT `sub` claim via `resolve_tenant()`.

## Fix applied

Deleted Alex's membership row to the test org:

```sql
DELETE FROM memberships WHERE id = '97103602-aa0f-4ff2-8f26-2fa840537841';
```

This was chosen over alternatives (e.g., editing `created_at` to win the tiebreak) because it permanently removes the ambiguity rather than just re-winning today's tie. It only affects Alex's access to the unrelated test org — `t10@t.com`'s ownership and the test org's own data were untouched. Verified post-fix: Alex now has exactly one membership row (to his real org), so `resolve_tenant()` has no tie to break.

## Follow-up question: does the duplicate org name ("Aifficient" vs "Aifficient ") pose any risk?

**No — verified as cosmetic only.** Every org lookup in both backend and frontend keys exclusively off `organizations.id` (UUID) via `Membership.organization_id` — never off `name`. There is no `UNIQUE` constraint on `organizations.name` (`backend/migrations/versions/ea9e76f73816_create_users_organizations.py:31` — non-unique index only), and the rename endpoint (`backend/modules/organization/router.py:36-53`) performs no uniqueness check. The "type org name to confirm deletion" UI safeguard compares against the *current session's own* org name, not a lookup key, so it cannot be tricked by a same-named org elsewhere. No name-based join/lookup/search feature exists anywhere in the codebase.

## Outstanding items (not yet implemented — for follow-up, not urgent)

1. **No user-facing "current organization" concept.** There is no way for a user to see or choose which org they're acting in — it's entirely an invisible server-side heuristic. Consider a persisted, explicitly-chosen "active organization" instead of the implicit `resolve_tenant()` tiebreak.
2. **`MembersService.reset_password` silently sets membership status to `PENDING`.** This coupling is surprising (a password reset shouldn't affect org membership state) and was the actual mechanism that created the dormant landmine. Worth reconsidering.
3. **`activate_pending_memberships()` runs unconditionally and globally on every login/password-reset**, silently reactivating dormant memberships in unrelated orgs with no user notice or confirmation. Consider scoping this more carefully or surfacing it to the user.
4. **Cosmetic cleanup**: rename the test org (`65198877…`) back to something distinct from "Aifficient" to avoid future confusion, since it now shares a near-identical display name with Alex's real org.
5. **Duplicated tenant-ranking logic** exists in two places (`backend/modules/auth/tenant.py` and `backend/modules/auth/router.py:60-77`) — a future fix to one could silently miss the other. Consider consolidating into a single shared function.
