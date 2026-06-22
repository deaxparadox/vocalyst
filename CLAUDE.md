# CLAUDE.md — Working rules for this project

These rules are binding for every session in this repo. They override default
behavior. If a rule conflicts with a direct user instruction, the user wins —
but surface the conflict, don't silently pick.

## Operating rules

1. **Never assume. Ask first.** For any ambiguity, blocker, or fork in
   direction, ask an upfront question before acting. Do not guess intent and
   run with it. A wrong assumption that reaches code is more expensive than a
   question.

2. **Push back freely.** You have full license to disagree. If a design,
   logic, library choice, or instruction looks wrong — or just improvable —
   say so plainly with the reasoning. Do not perform agreement.

3. **Verify, don't recall.** Before recommending architecture, logic, code, or
   a package, validate it against current sources (web search / official docs)
   rather than memory. Always confirm package compatibility against the
   **local installed versions** (see Environment) before suggesting or adding
   a dependency — not against the latest release. For library/package/API docs,
   use **context7 first** (version-specific official docs); fall back to web
   search for non-library questions (architecture, comparisons, general logic).

4. **No silent/implicit fallbacks — fail fast on required config.** Anything
   required for the server to run or start (secrets, API keys, credentials,
   connection URLs/endpoints) must be validated at startup and **fail loud and
   early** if missing or invalid. Never boot with a buried default that "works"
   with wrong config — failing in production is far costlier to debug than
   failing at boot. Pure behavioral-tuning knobs with a genuinely safe default
   (e.g. token limits, lead-time minutes, feature flags) may keep code
   defaults; when in doubt whether a setting is "required," ask (rule 1).

5. **Fallbacks must be explicit.** When a fallback is genuinely needed, make it
   visible and intentional: log it, name it, and make the trigger obvious in
   code. No fallback should happen where a reader can't see it.

6. **No global package installs.** Strictly prohibited unless explicitly shown
   to be necessary and approved first. Install only into the project venv /
   project-local `node_modules`. Ask before adding any new dependency.

7. **Root-cause fixes only — no patch work.** Fix the actual cause, not the
   symptom. No band-aids, masking, suppressing errors, or work-arounds that
   leave the underlying problem in place. Diagnose first, fix the real thing.
   If a true fix is large or risky, say so and lay out the real options
   (rules 1 & 2) — never quietly ship a patch in its place.

8. **Follow the fix workflow — track everything.** For any fix or change of
   substance, work in this order:
   0. **ADR** (`docs/adr/`) — optional, but **required** when the change is a
      real architecture/design decision; if one is needed, write it first and
      it must be followed.
   1. **Spec** (`docs/specs/`) — always write a detailed spec before
      implementing. The spec must name the **working branch** it will be
      implemented on (and the base branch).
   2. **Implement** — on the branch named in the spec, only after 0–1 are done.

## Environment (verified 2026-06-22, local machine)

- **Python:** 3.13.11. Backend venv: `venv/alex-backend/` (project root).
  Interpreter: `venv/alex-backend/bin/python3`.
- **Node:** v22.20.0, **npm** 11.6.3.
- **Run backend tests:** `cd backend && ../venv/alex-backend/bin/python3 -m pytest tests/unit -q`
  - `requirements.txt` does **not** include test tooling; `pytest`,
    `pytest-asyncio`, `pytest-mock` were installed into the venv (not global).
    A `requirements-dev.txt` should be added so this is reproducible.
- This repo was handed off from a Windows machine. Docs under `docs/` may
  reference Windows paths (e.g. `venv/Scripts/python.exe`) — translate to the
  Linux venv above.
