# Session Handoff — Voice Agent Debug & Re-architecture (2026-06-22)

> **Purpose:** full migration record so another engineer/session can continue
> without re-deriving anything. Captures every branch, commit, test call,
> finding, fix, decision, and open item from this session.
>
> **Companion docs (read these too):**
> - `docs/VOICE_AGENT_ISSUES_2026-06-22.md` — the deep investigation + fix log (Appendices A–H).
> - `docs/adr/0001-llm-tools-over-regex-intent-routing.md` — the architecture decision.
> - `docs/specs/booking-tool-calling-spec.md` — the re-architecture spec + rollout.

---

## 0. TL;DR for the next person

- The voice agent (outbound SDR, LiveKit + Deepgram STT + ElevenLabs TTS + GPT-4o) qualifies well but kept failing at the **booking handoff**. We fixed a cascade of issues across 5 real test calls.
- **`fix/voice-agent-echo-barge-in` (5 commits) is the shippable pilot branch.** Stable; verified by tests.
- A re-architecture (LLM drives via **tools/function-calling**, regex only at the edges) is **decided (ADR 0001), spec'd, and started** on `feat/booking-llm-tools` (Increment 1 done, flagged OFF).
- Two more branches are parked for **Phase 2**: `spike/livekit-noise-cancellation` (echo fix, needs LiveKit upgrade) and the future native-turn-detection work.
- **Do immediately:** fix the lead **timezone** bug (caused "tomorrow → 5:30 AM"); update the live `.env` (below).

---

## 1. System under work

Per-call voice agent that drives a live PSTN call:
- **Transport:** LiveKit Cloud (`wss://…livekit.cloud`), raw `livekit` rtc SDK **0.21.0** (NOT the agents framework).
- **STT:** Deepgram nova-3 (`modules/stt/`). **TTS:** ElevenLabs (`modules/tts/`).
- **Brain:** GPT-4o via `modules/ai/openai_client.py` → `AIService` (`modules/ai/service.py`) → `ConversationOrchestrator` (`modules/ai/orchestrator.py`).
- **Booking:** `modules/ai/booking_handler.py` (deterministic phase machine) + `booking_intents.py` + `booking_state.py` + `modules/calendar/service.py` (Google Calendar) + email confirmation.
- **Playbook/qualification:** `modules/ai/prompts.py`, `conversation_flow.py`, `qualification.py`, `modules/playbook/`.

Reported symptoms (original): hallucination, random answers mid-call, agent interrupting itself/the user. Later: booking phase "doing random things."

---

## 2. Branch & commit map

Current branch when this doc was written: **`feat/booking-llm-tools`**. Working tree clean.

### `fix/voice-agent-echo-barge-in` — SHIP THIS (pilot-ready)
Branched from `main`. 5 commits:

| Commit | What |
|--------|------|
| `16198bc` | Stop self-echo hallucination + non-aggressive barge-in (echo/confidence filters, config sanity, prompt guardrails) |
| `23c6815` | Break asking-time deadlock; stop GPT inventing slot times |
| `60ccd0e` | No midnight auto-book; re-offer in CONFIRMING; slot lead-time buffer |
| `dd92a24` | De-duplicate system prompt; remove "override-stacking" |
| `fe68512` | Look ahead when a day is empty; robust date-only via `has_time` |

### `spike/livekit-noise-cancellation` — PARKED (Phase 2)
Branched from `dd92a24`. 1 commit:
| `d1a71e0` | Gated LiveKit Cloud BVC noise/echo cancellation on inbound audio (off by default; needs the LiveKit upgrade to activate) |

### `feat/booking-llm-tools` — IN PROGRESS (re-architecture)
Branched from `fix/…fe68512`. 2 commits:
| `15622a3` | ADR 0001 + booking tool-calling spec |
| `ad38571` | Increment 1 — compliance guard + LLM booking tools + client tool-calling (flagged OFF) |

> Nothing is merged to `main` yet. `feat/` contains everything from `fix/` plus the ADR/spec/Increment-1.

---

## 3. The 5 test calls analyzed (chronological)

All are `call-a93db1f7-*` JSON transcripts the user shared from `~/Downloads`. The `latency_ms: 0, tokens: 0` signature on an assistant turn = the **BookingHandler** spoke (no LLM); `latency_ms > 0` = **GPT** spoke.

| Call (suffix) | What it showed | Outcome |
|---------------|----------------|---------|
| `…be0dd174b0` | Infinite "I didn't quite catch that" loop; GPT invented slots ("10 AM tomorrow") that didn't match real calendar | → fixes `23c6815` (loop-breaker, no-invented-times) |
| `…754f434556` | Booked a **midnight** meeting from date-only input; CONFIRMING ignored availability Qs; offered a slot then "already passed" | → fixes `60ccd0e` (date-only, confirming re-offer, lead buffer) |
| `…65f33e14fe` | "no openings today" repeated; "tomorrow" booked **5:30 AM** (timezone). User hypothesis: "no native audio cancellation." | → fixes `fe68512` (look-ahead, `has_time`). Hypothesis verdict: half-right (see §6) |
| `…fa7ece81ee` | **BookingHandler never engaged at all** — every turn was GPT ad-libbing "I'll find a time / follow up" but never booking | → root cause: brittle regex intent detection (see §5) → drove ADR 0001 |
| (the user's audio-overlap hypothesis call) | Repetition was booking logic, not duplicated audio (turns 6s apart, latency 0, one audio each) | → confirmed in Appendix H |

---

## 4. All issues found + status (see VOICE_AGENT_ISSUES Appendices for detail)

### Audio / turn-taking (Appendix A–F)
1. 🔴 `PHONE_CALL_BARGE_IN_ENABLED` had been flipped `False→True` in a prior commit, **undoing a shipped client fix** → self-interruption. **Fixed:** kept enabled but made barge-in robust (echo + confidence + min-chars + cooldown), and blocking only applies when barge-in disabled.
2. 🔴 `BARGE_IN_PARTIAL_MIN_CHARS=2` (a 2-char noise token interrupted the agent) → **15**.
3. 🔴 **No PSTN echo suppression** — agent transcribed its own voice. **Fixed (interim):** text-similarity + confidence echo filter in `orchestrator.py` (`_is_echo_of`, `_should_drop_transcript`). **Proper fix:** LiveKit Cloud BVC (spike branch, Phase 2).
4. 🟠 No transcript **confidence gate** → added `STT_MIN_CONFIDENCE=0.4`.
5. 🟠 `.env.example` had aggressive `DEEPGRAM_PHONE_ENDPOINTING_MS=750` (comment says it caused mid-sentence cut-ins) → **1200**.
6. 🟡 Late `target_participant` assignment is a no-op for STT (documented; minor).
7. ✅ **CORRECTED:** earlier "sample-rate mismatch" is **NOT a bug** — `rtc.AudioStream` defaults to resampling to 48 kHz (verified by SDK introspection).
8. 🟡 RAG prompt said "prioritize" retrieved chunks (documented).
9. 🟡 `OPENAI_MAX_TOKENS=320` could truncate → **400**; temperature `0.4 → 0.3`.

### Booking flow (Appendix D, E, H)
- Infinite ASK_TIME loop → attempt counter + offer-slots + escalate to human handoff.
- GPT inventing specific times → personas/guardrails forbid it; only the system surfaces real slots.
- Date-only ("the 25th"/"tomorrow") booking midnight/5:30 AM → `SlotPreference.has_time` flag (primary) + `_is_date_only` local-midnight backstop. **Note:** a UTC-midnight backstop was tried and reverted (it regressed PST — 4 PM PST is UTC-midnight).
- "no openings today" repetition → `_pick_and_confirm` look-ahead to next available day.
- CONFIRMING ignored "what's available" → now re-offers; "you pick" books earliest.
- Imminent slot lapsing ("already passed") → `CALENDAR_MIN_LEAD_MINUTES=30` buffer.

### Prompt (Appendix F.2)
- System prompt stated the same rules 2–3× and used an "override anything above" framing. De-duplicated to one rule per altitude; `787 → 623` tokens/turn.

---

## 5. The root cause behind `…fa7ece81ee` (why the re-arch)

Booking only starts when **regex/keyword intent detection** fires, then a **rigid phase machine** takes over and bypasses the LLM. Verified failures (run against the live detectors):
- `_agent_offered_meeting` misses "**scheduling**" (`"schedule"` is not a substring of `"scheduling"`) and "**discovery call**" — the exact phrasing this playbook uses.
- A bare date "**22**" (answering "what day works?") is detected as neither confirmation nor booking intent.
- `detect_booking_intent` sees the user text in isolation, so "Yes"/"22" → "none".

Result: the handler **never engaged**; GPT promised "I'll find a time / follow up" forever. **My round-2 prompt change (GPT stops proposing concrete times) removed the fallback that had been masking this** — turning a flaky handoff into a hard stall. This is a *structural* mismatch (deterministic machine bolted onto an LLM), which is why we chose to re-architect rather than keep patching.

---

## 6. User hypotheses we evaluated (verdicts)

- **"No native LiveKit TTS cancellation when the user speaks."** *Half-right.* We have no LiveKit-*native* turn detection (we hand-roll it; on phone with barge-in off it can't interrupt). But the specific repetition was booking logic, not duplicated audio.
- **"Why regex when we have an LLM?"** *Right, with nuance.* Regex is wrong for *conversational intent/routing* (LLM's job) but *right* for (a) tool-side validation and (b) compliance tripwires (opt-out/DNC/abuse/injection) where a false negative is a liability — which is PRD-required. This shaped ADR 0001.
- **"Merge the noise-cancellation branch into fix?"** *Decided NO* — it's inert until the LiveKit upgrade; keep `fix/` clean and land NC with the upgrade.
- **"Rigid vs flexible."** Current system is **sturdy** (won't crash) but **rigid** (can't handle off-script speech). You can't tune rigidity into flexibility — flexibility needs the rebuild. But it's a *sequence*: ship the patched/rigid version for a controlled pilot now; rebuild for flexibility in Phase 2.

---

## 7. Architecture decision (ADR 0001) + re-arch status

**Decision:** the LLM drives the conversation and calls **tools** (`check_availability`, `book_meeting`, `end_call`); deterministic code is confined to **tool-side validation** and a **compliance/safety guard**. Removes the regex intent gate and the rigid phase machine. Pairs with the LiveKit 1.x upgrade (their framework is built around this).

**Rollout (spec §4), flagged by `LLM_BOOKING_TOOLS_ENABLED` (default off):**
- **Increment 1 — DONE (`ad38571`), inert/flagged off:**
  - `modules/ai/compliance.py` — deterministic opt-out/DNC/abuse/injection tripwire (high-precision; doesn't fire on normal objections). 76-test file.
  - `modules/ai/booking_tools.py` — tool schemas + `BookingToolExecutor` reusing `CalendarService`/`BookingMemory`; enforces offered-slot/future/lead-time/valid-email; look-ahead; returns ground truth. Tested w/ mocked calendar.
  - `openai_client.complete_with_tools` — one tool round, parses tool_calls + raw assistant message for the loop.
  - `settings.LLM_BOOKING_TOOLS_ENABLED` (off), `LLM_BOOKING_MAX_TOOL_ROUNDS=3`.
- **Increment 2 — TODO:** wire the tool-execution loop into `AIService.respond_turn`/orchestrator behind the flag; replay the 3 failing transcripts as e2e tests; live-call validation. *This is the cutover — review ADR/spec before doing it.*
- **Increment 3 — TODO:** flip default on; then remove the regex intent path + phase machine.

---

## 8. LiveKit research findings (Appendix F.1, G)

- We're on **LiveKit Cloud** → Krisp/BVC noise+echo cancellation IS available to us.
- The plugin `livekit-plugins-noise-cancellation` requires `livekit>=0.21.3` and resolves to `livekit 1.1.10`; we pin **0.21.0**. So **the echo fix is coupled to the LiveKit 0.21→1.x upgrade** (a Phase-2 effort with breaking-change potential — regression-test transport/STT/TTS).
- Exact API to use after upgrade: `AudioStream(track, noise_cancellation=noise_cancellation.BVCTelephony())` (telephony/SIP variant). Spike already wires this behind `LIVEKIT_NOISE_CANCELLATION_ENABLED` with graceful fallback.
- LiveKit 1.x also brings the **model-based turn detector + adaptive interruption** (the real fix for the native-interruption gap).

---

## 9. Config / `.env` actions for the operator (NOT auto-applied)

The deployed `backend/.env` overrides code defaults and was intentionally **not** edited. Update it per environment:
- `OPENAI_TEMPERATURE=0.3`, `OPENAI_MAX_TOKENS=400`
- `DEEPGRAM_PHONE_ENDPOINTING_MS=1200` (confirm not 750)
- `PHONE_CALL_BARGE_IN_ENABLED` — currently `false` in the live `.env`. With the robustness fixes it's safe to set `true` (PRD wants barge-in), **but validate on a live call first**.
- **Lead `timezone`** — the "5:30 AM" booking means leads default to UTC when they should be IST (or the lead's real tz). **Find where the call/lead timezone is set and fix it — highest-impact, cheap.**
- Leave `LLM_BOOKING_TOOLS_ENABLED=false` and `LIVEKIT_NOISE_CANCELLATION_ENABLED=false` until their respective phases.

---

## 10. Tests — how to run & known state

- Test interpreter (has `livekit` etc.): `backend/venv/Scripts/python.exe` (Windows). The system Python lacks `livekit`.
- Run: `cd backend && venv/Scripts/python.exe -m pytest tests/unit/<file> -q`
- **New tests this session (all pass):** `test_compliance_unit.py`, `test_booking_tools_unit.py`, `test_openai_tools_unit.py`, plus regressions added to `test_booking_workflow_fixes.py` and an updated `test_deepgram_endpointing_unit.py`.
- **Known PRE-EXISTING failures (not ours): ~16** in `test_booking_handler_unit.py`, `test_booking_workflow_fixes.py`, `test_calendar_*`, `test_conversation_flow_unit.py` — all **time-based test rot** (hardcoded past dates → "that time has already passed") + one stale `call_complete` expectation. They fail identically on a clean tree. **Recommend a date-relative cleanup pass** so green/red is trustworthy.
- Also `test_recording_unit.py`/`test_livekit_egress_unit.py` fail in the *full* suite due to test-ordering pollution but pass in isolation (pre-existing, unrelated).

---

## 11. Key files (quick map)

- `modules/ai/orchestrator.py` — live loop; echo/confidence filter (`_is_echo_of`, `_should_drop_transcript`), barge-in, `_safe_speak` (phone-block only when barge-in off), recovery, handoffs.
- `modules/ai/service.py` — `respond_turn` (prompt build → GPT → persist); where Increment 2 wires the tool loop.
- `modules/ai/booking_handler.py` — current phase machine (look-ahead, `has_time` date-only, deferral/wants_options handling). To be retired in Increment 3.
- `modules/ai/booking_intents.py` — `SlotPreference` (now has `has_time`), `extract_slot_preference`, `detect_booking_intent` (the brittle regex layer).
- `modules/ai/booking_tools.py` / `compliance.py` — the NEW tool path (Increment 1).
- `modules/ai/prompts.py` / `conversation_flow.py` — system prompt (de-duplicated) + flow/booking-truth blocks.
- `modules/calendar/service.py` — `get_free_slots` (work window + `CALENDAR_MIN_LEAD_MINUTES` buffer), `is_slot_available`, `book_meeting`.
- `modules/livekit/transport.py` — `AudioStream`; `noise_cancellation` hook (spike).

---

## 12. Recommended path forward (my genuine opinion)

1. **Ship `fix/voice-agent-echo-barge-in` now** — open the PR; it's a real, verified improvement.
2. **Fix the lead timezone bug immediately** (cheap, high-impact; poisons booking regardless of logic).
3. **For the pilot, narrow the booking UX** to dodge the hardest case: offer **2 fixed slots** ("Tuesday 2pm or Wednesday 10am?") or **"I'll text/email you times to confirm,"** instead of open-ended "what day works?". Open-ended date capture over a noisy line with no echo cancellation is the most failure-prone path.
4. **Phase 2 (deliberate, not rushed):** LiveKit 0.21→1.x upgrade → enable Cloud BVC echo cancellation (spike branch) → finish the tool-calling re-arch (Increments 2–3) → add native turn detection. This is what turns "sturdy but rigid" into genuinely flexible.
5. **Tighten process:** env/code parity (the barge-in regression came from a drifted value) + clean the date-rot tests so regressions are obvious + test against **live calls with logs**, not just transcripts.

### Honest caveats
- All fixes were verified against **transcripts + unit tests**, not live audio. Echo, talking-over, and timezone are environmental — need real-call validation.
- The system is tightly coupled: my prompt change was correct but had a second-order effect (unmasked the intent gap). The ADR architecture is what removes that fragility.

---

## 13. Immediate next action for the new session

- If continuing the re-arch: implement **Increment 2** on `feat/booking-llm-tools` (wire the tool loop behind `LLM_BOOKING_TOOLS_ENABLED`, add transcript-replay e2e tests). Review ADR 0001 + spec first.
- If shipping the pilot: open the PR for `fix/voice-agent-echo-barge-in`, apply the §9 `.env` changes, fix timezone, and consider the §12.3 booking-UX narrowing.
