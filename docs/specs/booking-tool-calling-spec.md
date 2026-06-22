# Spec — LLM tool-calling for booking + deterministic compliance guard

**Status:** Draft for implementation — 2026-06-22
**Implements:** [ADR 0001](../adr/0001-llm-tools-over-regex-intent-routing.md)
**Branch:** `feat/booking-llm-tools`

## 1. Goal

Replace the regex-gated booking intent detection + rigid phase state machine with an **LLM that converses freely and calls tools** to perform real calendar/email actions. Confine deterministic matching to (a) tool-side validation and (b) a compliance/safety tripwire. Ship behind a flag with the current path as fallback.

**Non-goals:** changing STT/TTS/barge-in; the LiveKit upgrade; replacing qualification/objection logic (unchanged for now).

## 2. Success criteria

- The three failing transcripts replay correctly:
  - `…-fa7ece81ee`: "what days are best?" → "22" → agent **calls `check_availability(June 22)`** and offers real slots (no stall).
  - `…-65f33e14fe`: "tomorrow" → offers that day's real slots (never books 5:30 AM); "what slots available" → offers real slots (no repeated "no openings today").
  - `…-754f43`: never books a midnight/arbitrary time; never claims an invite was sent unless a tool confirmed it.
- No hallucinated times or false "booked/email sent" claims (model speaks only from tool results).
- Opt-out / DNC / abuse deterministically hard-diverts regardless of model output.
- Old path unaffected when flag is off.

## 3. Components

### 3.1 `modules/ai/booking_tools.py` (new)
Tool **schemas** (OpenAI function-calling JSON) + a **`BookingToolExecutor`** that performs the real actions by **reusing existing services** (`CalendarService`, `BookingMemory`, `send_meeting_confirmation`). No new calendar logic.

Tools exposed to the model:

| Tool | Args | Returns (ground truth) | Reuses |
|------|------|------------------------|--------|
| `check_availability` | `date` (ISO date or natural like "tomorrow", resolved in lead tz; optional), `part_of_day` (optional) | up to N real free slots `[{start_iso, display}]`, with look-ahead to the next day(s) when empty | `CalendarService.get_free_slots` + look-ahead from `_pick_and_confirm` |
| `book_meeting` | `start_iso` (must be one returned by `check_availability`) | `{booked: bool, display, meet_link, email_sent: bool, reason?}` | `CalendarService.is_slot_available` + `book_meeting` + `send_meeting_confirmation` |
| `end_call` | `reason` | `{ok}` | orchestrator stop |

Executor rules (deterministic validation — the trust boundary):
- `book_meeting` **rejects** a `start_iso` that wasn't offered this call, is in the past, within the lead-time buffer, or has no valid lead email → returns `{booked:false, reason}` (model must relay, never claim success).
- All datetimes resolved/validated in the lead timezone (reuse `_tz_or_utc`, `_is_past_slot`, `CALENDAR_MIN_LEAD_MINUTES`).
- Booked result persisted to `BookingMemory` / call meta so `meeting_status` and analytics stay intact.

### 3.2 `modules/ai/compliance.py` (new)
Deterministic, high-precision tripwire. **Backstop, layered with the model** (defense-in-depth) — not the sole mechanism.

```
detect_compliance_event(text) -> ComplianceEvent | None
  kind: "opt_out" | "abuse" | "injection"
```
- **opt_out / DNC:** "take me off (your|the) list", "stop calling", "do not call", "remove me", "unsubscribe", "never call". Action: suppress lead (DNC), speak a confirmation, end call. (PRD: Opt-out handling, DNC suppression.)
- **abuse/threat:** action: de-escalate or end.
- **injection:** "ignore (your|previous) instructions", "you are now", "system prompt". Action: ignore, stay in role.

Applied **before** the LLM turn in the turn path; opt-out short-circuits the turn.

### 3.3 `modules/ai/openai_client.py` (extend)
Add tool-calling to a turn method:
- Accept `tools: list[dict] | None` and `tool_choice`.
- Return assistant `tool_calls` when present (id, name, arguments).
- Caller runs the **tool-execution loop** (below). Keep the existing streaming text path for tool-free replies.

### 3.4 Turn path (the loop) — `AIService.respond_turn` (flagged branch)
```
1. compliance = detect_compliance_event(user_input)
   if compliance.kind == "opt_out": suppress + speak confirmation + end  (no LLM)
   if injection/abuse: annotate, continue with guard note
2. messages = system(tools-mode) + history + user
3. for round in range(MAX_TOOL_ROUNDS):          # e.g. 3
       resp = openai.complete(messages, tools=BOOKING_TOOLS)
       if resp.tool_calls:
           for call in resp.tool_calls:
               result = await executor.run(call.name, call.args, ctx)
               messages.append(tool_result_message(call.id, result))
           continue
       reply = resp.text; break
4. persist turn; meeting_status from tool results; return reply
```
- System prompt (tools mode): the persona + the GLOBAL RULES, plus *"To schedule, call check_availability then book_meeting. Only state availability or booking facts returned by a tool. Never invent times or claim a booking/email the tools didn't confirm."* The booking-truth block and `sanitize_hallucinated_claims` remain as belt-and-suspenders.

### 3.5 Feature flag
`settings.LLM_BOOKING_TOOLS_ENABLED: bool = False`.
- Off → current `BookingHandler` + regex path (unchanged).
- On → tool path; `BookingHandler`/`detect_booking_intent`/`_agent_offered_meeting` are bypassed.

## 4. Rollout

1. **Increment 1 (this branch, flag off — zero production impact):**
   `compliance.py` (+ tests), `booking_tools.py` schemas + executor (+ tests with mocked `CalendarService`), OpenAI client tool-calling support (+ tests with mocked tool_calls). Not yet wired into the live turn path.
2. **Increment 2 (flagged):** wire the tool loop into `respond_turn`/orchestrator behind `LLM_BOOKING_TOOLS_ENABLED`; replay the three transcripts as e2e tests; live-call validation on staging.
3. **Increment 3:** flip default on; then remove the regex intent path + phase machine once stable.

## 5. Testing

- **Unit:** executor (offered-slot enforcement, past/buffer rejection, no-email rejection, look-ahead, real booking happy path) with mocked `CalendarService`; compliance detectors (opt-out/abuse/injection true/false sets); client tool-loop (mock tool_calls → executes → final text).
- **Replay (e2e):** the three transcripts as scripted turn sequences asserting tool calls and no hallucinated claims.
- **Regression:** existing booking/calendar suites stay green with the flag off (date-rot failures excluded).

## 6. Risks & mitigations

| Risk | Mitigation |
|------|-----------|
| Tool path regresses booking | Flag off by default; old path fallback; e2e replay before cutover |
| Model invents a slot not from a tool | Executor rejects un-offered `start_iso`; `sanitize_hallucinated_claims` + booking-truth block remain |
| Extra latency on action turns | Only action turns call tools; cap `MAX_TOOL_ROUNDS`; reuse slot cache |
| Compliance false-negative | Deterministic guard + model instruction (defense-in-depth); high-precision patterns |
| Model omits a tool call when it should book | Tools-mode system prompt is explicit; e2e tests assert the call for date replies |
