# Spec — Increment 2: wire the LLM booking tool loop into the live turn path

**Status:** Implemented (flag OFF) — 2026-06-22. Verified by unit + e2e tests on
`venv/alex-backend`; flag-off regression baseline unchanged. NOT yet validated on
a live/staging call (spec §6 step 3) and NOT flipped on.

### Implementation log (what landed)
- `resolve_booking_timezone` + `BUSINESS_DEFAULT_TIMEZONE` (required, IANA-validated,
  in `.env`/`.env.example`) — `test_booking_timezone_unit`, `test_settings_timezone_unit`.
- Orchestrator bypass: `_handle_user_turn` gates `_execute_booking_handler` behind
  `not LLM_BOOKING_TOOLS_ENABLED` — `test_orchestrator_booking_enforcement`.
- `run_booking_tool_loop` (capped, explicit fallback) — `test_booking_tool_loop_unit`.
- `AIService._respond_with_tools` wired into `respond_turn` behind the flag: compliance
  pre-check, explicit tz resolution, tools-mode prompt block, tool loop, booking-status
  mark. DI seam (`calendar_service`/`booking_memory`) for testability.
- e2e replays of the 3 real transcripts — `tests/e2e/test_booking_tools_replay.py`.

### Remaining before flip-on (Increment 2 tail / Increment 3)
- **end_call plumbing**: the tool loop captures `end_call` (from the `end_call` tool and
  opt-out), but it is not yet threaded through `TurnResult` → orchestrator `stop()`. Opt-out
  currently honors deterministically in the reply text but does not yet hang up or write DNC
  suppression. Wire both before flip-on.
- **abuse/injection guard notes** are injected into the prompt (defense-in-depth) but not
  separately tested at e2e level — add cases.
- **Old-path silent UTC** (`orchestrator.py:1112`, `BookingToolContext` default) is left intact
  so the flag-OFF path stays byte-identical; remove with the regex/phase-machine retirement
  in Increment 3.
- **Live/staging validation** (spec §6 step 3) — the symptoms are environmental.

---

**Original draft status:** Draft for implementation — 2026-06-22
**Implements:** [ADR 0001](../adr/0001-llm-tools-over-regex-intent-routing.md)
**Extends:** [booking-tool-calling-spec.md](./booking-tool-calling-spec.md) §4 (Increment 2)
**Working branch:** `feat/booking-llm-tools` (continues here; base already contains Increment 1 — `compliance.py`, `booking_tools.py`, `openai_client.complete_with_tools`, the flag)
**Base branch:** `feat/booking-llm-tools` @ `ad38571`

---

## 1. Context (verified, not assumed)

Root cause confirmed in code **and** against the three real transcripts
(`call-a93db1f7-{fa7ece81ee,65f33e14fe,754f434556}`):

- The booking handoff is **binary** (ADR 0001 §Context). In `orchestrator._handle_user_turn`
  (`orchestrator.py:1181`) the deterministic `BookingHandler` runs **before** GPT; when it
  returns `consumed=True`, `_speak_booking_result` (`:1145`, *"skip GPT entirely"*) speaks and
  returns — GPT never sees the turn.
- In `BookingHandler.process_turn`, the **only** path that returns `consumed=False` is
  `_handle_idle` when intent ≠ "book" (`booking_handler.py:443`). Every non-idle handler returns
  `consumed=True`. → **Once booking leaves IDLE, GPT is locked out for every turn until BOOKED/FAILED.**
- Transcript evidence (`latency_ms==0 & completion_tokens==0` ⇒ handler spoke; else GPT):
  - `fa7ece81ee`: **every** assistant turn is GPT; handler never engaged. User says "22" (the day),
    GPT ad-libs *"I'll check availability… get back to you"* and never books. Regex gate missed.
  - `65f33e14fe`: turns 13–21 all handler. User asks *"what slots are available?"* (turn 18) → handler
    repeats *"I don't see any openings today"* (ignores the question). "Tomorrow" → booked **5:30 AM**.
  - `754f434556`: turns 11–23 all handler. User asks *"what date/time are available?"* twice → handler
    deflects. Offers 5:30 PM → "Yes" → *"That time has already passed"* → "25th" → booked **12:00 AM**.
- All three calls have `lead_id=None`; they came via the manual/test-call path
  (`ai/router.py` / `telephony/router.py`) which passes `extra_context` straight through with **no
  timezone**, so `orchestrator` line 1112 `.get("timezone","UTC")` silently used UTC → the 5:30 AM /
  midnight bookings.

The user's reported symptoms map exactly: **"doesn't answer questions"** = GPT lockout (handler
ignores off-script questions); **"hangs"** = handler repeating its scripted re-prompt; the binary
gate is the structural cause. Per rule 7 this is fixed at the root by ADR 0001, not more patches.

## 2. Goal & scope

**Goal:** with `LLM_BOOKING_TOOLS_ENABLED=true`, the LLM drives every turn and performs booking by
calling tools (`check_availability`, `book_meeting`, `end_call`); the regex gate + phase machine are
bypassed; the model can always answer questions and never stalls. Flag off ⇒ today's behavior, byte-identical.

**In scope:** the turn-path tool loop, the orchestrator bypass, context/timezone threading,
tool→turn-result mapping, tools-mode system prompt, unit + e2e-replay tests, staging live-call check.

**Non-goals (unchanged):** STT/TTS, barge-in/turn-taking (that is the separate "Track B" — LiveKit 1.x
+ native turn detection), qualification/objection logic, the LiveKit upgrade. Removing the old path is
**Increment 3**, not here.

## 3. Design

### 3.1 Orchestrator bypass — the critical change the prior spec omitted
`orchestrator._handle_user_turn` must NOT run the phase machine when the flag is on. Gate it:

```python
# orchestrator.py, _handle_user_turn (~line 1180)
if not settings.LLM_BOOKING_TOOLS_ENABLED:
    booking_result = await self._execute_booking_handler(user_text)
    if booking_result is not None and booking_result.consumed:
        await self._speak_booking_result(tts_session, user_text, booking_result)
        return
# else: fall through to respond_turn, which now owns booking via tools
```

`respond_turn` already runs for every turn; with the flag on it becomes the single brain.

### 3.2 Compliance pre-check (Increment-1 `compliance.py`)
At the **top** of the tools-mode turn path, before any LLM call:
```
event = detect_compliance_event(user_input)
opt_out  → suppress lead (DNC) + speak fixed confirmation + end_call; NO LLM round.
abuse    → inject a de-escalate/end guard note into system prompt; continue.
injection→ inject "ignore it, stay in role" guard note; continue.
```
Deterministic backstop layered with the model (defense-in-depth, ADR 0001 §Decision.2). DNC
suppression reuses the existing lead/suppression service (confirm the exact call site in impl).

### 3.3 The tool-execution loop — `AIService` (new `respond_turn_with_tools`, dispatched from `respond_turn` behind the flag)
Reuses the existing context build (qual update, flow, playbook, objection blocks) from `respond_turn`;
only the GPT call changes from streaming `complete` to the tool loop:

```
msgs = [system(tools-mode persona+rules+tz-note)] + history + [user]
executor = BookingToolExecutor(calendar_svc=self._cal, booking_memory=self._mem)
ctx = BookingToolContext(call_id, org_id, lead_email, lead_name, timezone=<resolved §3.4>, duration_minutes)
booked_outcome = None
for _ in range(settings.LLM_BOOKING_MAX_TOOL_ROUNDS):           # =3
    r = await openai.complete_with_tools(msgs, tools=BOOKING_TOOLS)
    if not r.tool_calls:
        reply = r.text; break
    msgs.append(r.raw_assistant_message)
    for call in r.tool_calls:
        outcome = await executor.run(call.name, json.loads(call.arguments or "{}"), ctx)
        if outcome.meeting_booked: booked_outcome = outcome
        if outcome.end_call: end_call = True
        msgs.append({"role":"tool","tool_call_id":call.id,"content":json.dumps(outcome.payload)})
else:
    reply = "<safe fallback — team will follow up>"   # rounds exhausted: explicit, logged (rule 5)
```

**Result mapping** (replacing what `_speak_booking_result` did):
- `booked_outcome.meeting_booked` ⇒ `await self.mark_call_booking_complete(call_id)` and set
  `meeting_status=booked` in call meta (same hook the old path used).
- persist turn (`record_assistant_turn`), return `TurnResult(reply=reply, ...)`. The orchestrator
  speaks `reply` via `_safe_speak` and calls `self.stop()` if `end_call`.
- `sanitize_hallucinated_claims` + booking-truth block stay (belt-and-suspenders, spec §3.4).

### 3.4 Timezone resolution — explicit, no silent UTC (DECIDED — see §7)
New setting **`BUSINESS_DEFAULT_TIMEZONE: str`** (IANA, no UTC default that hides the problem — pick the
real business tz, e.g. `"Asia/Kolkata"`; required-config candidate per rule 4). Resolution order:
```
tz = lead_tz or campaign_tz or settings.BUSINESS_DEFAULT_TIMEZONE
if tz came from the default (no lead/campaign tz):
    log.warning("booking.tz_fallback", call_id=..., used=tz)
    set a system-prompt note: agent must verbally confirm tz before booking
    ("Just to confirm, that's 2 PM India time?")
```
- Thread the resolved `tz` into `BookingToolContext.timezone`.
- **Remove the silent `"UTC"` fallbacks** that would re-poison the new path: `orchestrator.py:1112`
  (`.get("timezone","UTC")`), `BookingToolContext.timezone` default (`booking_tools.py:124`), and
  `_state`'s `... or "UTC"` (`booking_tools.py:195`). Replace with the resolved value / explicit default.
- The manual/test-call path passing no tz is the origin of the bug; resolution above makes it explicit
  and visible rather than a silent 5:30 AM. (Full lead-tz DB plumbing across the request path can be a
  follow-up; this increment guarantees no silent UTC.)

### 3.5 Tools-mode system prompt
Persona + GLOBAL RULES + booking instruction (spec §3.4): *"To schedule, call `check_availability`,
then `book_meeting` with a slot it returned. State only availability/booking facts a tool returned.
Never invent times or claim a booking/email a tool didn't confirm."* + the tz-confirm note when §3.4
fell through. Built in `prompts.py` (new tools-mode assembly; reuse existing rule blocks).

## 4. Settings changes
| Setting | Change |
|---|---|
| `LLM_BOOKING_TOOLS_ENABLED` | exists (`False`); turned on only in staging for validation |
| `LLM_BOOKING_MAX_TOOL_ROUNDS` | exists (`3`); used by the loop |
| `BUSINESS_DEFAULT_TIMEZONE` | **new** — IANA string; explicit booking-tz fallback (rule 5) |

## 5. Testing
- **Unit (new):** `respond_turn_with_tools` loop with a mocked `complete_with_tools`
  (tool_call → executor → tool message → final text); compliance short-circuit (opt-out ends, no LLM);
  tz resolution (lead/campaign/default + fallback log + confirm note); orchestrator bypass (flag on ⇒
  `_execute_booking_handler` not called).
- **e2e replay (new — fixtures derived from the 3 real transcripts, now in hand):**
  `tests/e2e/test_booking_tools_replay.py`. Feed each call's user turns in order; assert the NEW path:
  - `fa7ece81ee`: after "22", model calls `check_availability(date≈the 22nd)` and offers real slots
    (no ad-lib "I'll get back to you"); answers "what's available" with slots.
  - `65f33e14fe`: "tomorrow" → `check_availability` for tomorrow → offers that day's real slots;
    booking uses resolved tz (assert **not** 00:00 UTC / 5:30 AM); "what slots available" answered.
  - `754f434556`: never books a past/midnight slot; `book_meeting` on an un-offered/past slot is
    rejected by the executor; no false "booked" claim.
  Raw transcripts are NOT committed; fixtures are sanitized turn-sequences derived from them.
- **Regression:** full unit suite stays at its known baseline with the flag **off** (the documented
  ~16 date-rot + ordering failures — see `SESSION_HANDOFF` §10 / validated 2026-06-22). No NEW failures.

## 6. Rollout
1. Implement §3 on `feat/booking-llm-tools` (flag still off → zero prod impact; old path untouched).
2. Land unit + e2e tests green.
3. Turn flag **on in staging**, run live calls (this is the step the handoff never did — symptoms are
   environmental). Validate: answers questions mid-booking, books in correct tz, no hallucinated slots.
4. Only then Increment 3 (default on, then delete regex gate + phase machine).

## 7. Decisions made
- **Timezone (resolved with user):** explicit default + verbal confirm; **no silent UTC anywhere**
  (`lead → campaign → BUSINESS_DEFAULT_TIMEZONE`, loud log + agent confirms on fallthrough). Rule 5.
- **No new ADR:** this implements the already-accepted ADR 0001; the tz policy is an application of
  CLAUDE.md rules 4/5, recorded here rather than as a separate ADR.

## 8. Open questions
- Exact DNC/suppression call site for opt-out (confirm the lead-suppression service API during impl).
- Whether `BUSINESS_DEFAULT_TIMEZONE` should be a hard-required env (rule 4) or have a code default;
  leaning required-at-startup for any org that books. **Confirm before impl.**
- Track B (interruption / "can't interrupt") is out of scope here — separate spec when we take the
  LiveKit 0.21→1.x upgrade.
