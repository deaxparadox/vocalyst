# Voice Agent Debug Report — Hallucination & Self-Interruption

**Date:** 2026-06-22
**Reviewer:** Senior engineering review (verification only — no code changed)
**Reported symptoms:** Agent hallucinates, gives random answers mid-conversation, and interrupts itself / the user.

---

## TL;DR

All three reported symptoms are real and trace to the **audio turn-taking layer**, not the LLM layer. The single biggest issue is a **regression in the most recent commit** (`0731920`) that re-enabled phone barge-in, undoing a fix that had been shipped specifically in response to client feedback (`2cd6f38 "Bug fix feedback by client"`).

The prompt construction, memory windowing, retry/recovery, and booking flow are sound. The problems are: phone barge-in re-enabled, an over-aggressive barge-in threshold, no PSTN echo/self-utterance suppression, and no transcript confidence gate.

---

## Severity Summary

| # | Severity | Issue | Symptom it causes | Location |
|---|----------|-------|-------------------|----------|
| 1 | 🔴 Critical | `PHONE_CALL_BARGE_IN_ENABLED` flipped `False→True` (regression) | Self-interruption / cut off mid-utterance | `backend/config/settings.py:160` |
| 2 | 🔴 Critical | `BARGE_IN_PARTIAL_MIN_CHARS = 2` too aggressive | Noise/echo cancels agent speech | `backend/config/settings.py:155` |
| 3 | 🔴 Critical | No PSTN echo / self-utterance suppression | Random answers, hallucination, feedback loop | `transport.py`, `orchestrator.py`, `service.py` |
| 4 | 🟠 High | FINAL transcripts processed with no confidence gate | Garbage-in → hallucination | `backend/modules/ai/orchestrator.py:740-753` |
| 5 | 🟠 High | `.env.example` ships `DEEPGRAM_PHONE_ENDPOINTING_MS=750` (code default is 1200) | Premature turn-end → interrupts the user | `backend/.env.example:81` |
| 6 | 🟡 Medium | Late `target_participant` assignment doesn't re-target live STT | Wider echo/crosstalk surface | `backend/modules/ai/orchestrator.py:538-539` |
| 7 | 🟡 Medium | STT hard-codes 48 kHz; SIP rate not validated (needs runtime verify) | Garbled transcription → hallucination | `orchestrator.py`, `transport.py:394` |
| 8 | 🟡 Medium | RAG prompt instructs model to "prioritize" retrieved chunks | Confident wrong answers | `backend/modules/ai/knowledge_context.py:12` |
| 9 | 🟡 Low | `OPENAI_MAX_TOKENS = 320` can truncate replies mid-sentence | Truncated spoken replies (quality) | `backend/config/settings.py:128` |

---

## Detailed Findings

### 🔴 #1 — `PHONE_CALL_BARGE_IN_ENABLED` re-enabled in the latest commit (REGRESSION)

**File:** `backend/config/settings.py:160`

Git history:

- `2cd6f38` **"Bug fix feedback by client"** → set `PHONE_CALL_BARGE_IN_ENABLED = False`, comment:
  > *"Disabled by default because PSTN echo / line noise can trigger false SPEECH_STARTED / PARTIAL events that cut the agent off mid-utterance."*
- `0731920` **"Call and email service"** (most recent commit) → flipped it back to **`True`** and rewrote the comment.

The orchestrator is written assuming this is `False`. `orchestrator.py:333` logs `PHONE_BARGE_IN_DISABLED` "when the flag is False (default)", and `_barge_in_suppressed` (`orchestrator.py:852`) short-circuits to *not suppressed* the moment the flag is `True`:

```python
if not self._is_phone_call or settings.PHONE_CALL_BARGE_IN_ENABLED:
    return False   # barge-in fully enabled on phone calls
```

With the current value, PSTN echo / line noise can interrupt the agent — exactly the symptom the client reported and the previous commit fixed.

**Confidence:** High. **Recommended fix:** Revert to `False`.

---

### 🔴 #2 — `BARGE_IN_PARTIAL_MIN_CHARS = 2` is far too aggressive

**File:** `backend/config/settings.py:155` — consumed at `orchestrator.py:722-727`

A **2-character** partial transcript triggers a barge-in (`BARGE_IN_ON_PARTIAL = True`). Any echo fragment, a cough, "uh", or a Deepgram noise-token of ≥2 chars cancels the agent's speech. Combined with #1 this makes the agent extremely twitchy.

**Recommended fix:** Raise to ~12–15 chars, and keep it strictly as a backstop to `SPEECH_STARTED`.

---

### 🔴 #3 — No PSTN echo / self-utterance suppression (root cause of hallucination)

**Files:** `transport.py:285`, `orchestrator.py:740-753`, `service.py`

The only echo defense is `ignore_identities` (`transport.py:285`), which drops the agent's **own LiveKit track**. But on a phone call the agent's voice also returns as **acoustic / line echo on the SIP caller's track** — the track being transcribed. There is:

- **No text-level dedup** of a user FINAL against the agent's last spoken line (verified: nothing compares against `get_last_assistant_text`).
- **No acoustic echo cancellation (AEC)** anywhere in the pipeline.

Result: the agent transcribes its own words, feeds them to GPT-4o as if the lead said them (`orchestrator.py:740-753` → `_handle_user_turn`), and replies to itself. On phone calls this can become a feedback loop (agent → echo → "user turn" → agent → …), which reads as "hallucinating, giving random answers in between."

**Confidence:** High — major contributor. **Recommended fix:** Drop a user FINAL when it is a near-match (normalized similarity) of the agent's last utterance, before calling `_handle_user_turn`.

---

### 🟠 #4 — FINAL transcripts processed with no confidence gate

**File:** `backend/modules/ai/orchestrator.py:740-753`

`event.confidence` is *logged* but never *used*. A low-confidence Deepgram FINAL (noise, echo, crosstalk) becomes a full GPT turn.

**Recommended fix:** Add `if event.confidence is not None and event.confidence < THRESHOLD: continue` before processing the FINAL.

---

### 🟠 #5 — `.env.example` endpointing contradicts the code default

**File:** `backend/.env.example:81`

`.env.example` sets `DEEPGRAM_PHONE_ENDPOINTING_MS=750`, but the code default is `1200` and the comment at `settings.py:106-108` states:
> *"750 ms was too aggressive and caused mid-sentence interrupts."*

If the deployed `.env` carries `750`, Deepgram closes a turn on a natural breathing pause and the agent starts talking → **"interrupting the user."** This is a second, independent path to the interruption symptom.

**Action:** Verify the live `.env`; set `DEEPGRAM_PHONE_ENDPOINTING_MS=1200`.

---

### 🟡 #6 — Late `target_participant` assignment is a no-op for STT

**File:** `backend/modules/ai/orchestrator.py:538-539`

`self._target_participant = human` is set *after* the STT session was already opened with `target_participant=None` (`orchestrator.py:347-353`). The `STTSession` captured `None` at construction (`streamer.py:81`, used in `_pump_audio` at line 119), so STT keeps consuming the `"*"` queue (all non-agent participants) for the whole call. Works for a single-caller room, but the comment "Lock STT onto the caller" is misleading (no-op) and widens the echo/crosstalk surface.

**Recommended fix:** Resolve the human identity *before* opening the STT session, or expose a method to retarget the live pump.

---

### 🟡 #7 — STT hard-codes 48 kHz; SIP frame rate not validated

**Files:** `orchestrator.py` (default `sample_rate=48000`), `deepgram_client.py:271`, `transport.py:394`

The orchestrator declares 48 kHz to Deepgram, but the inbound frame rate is never validated — `transport.py:394` constructs `AudioStream(track)` with no explicit rate. If the SIP leg delivers 8/16 kHz, Deepgram mis-decodes the PCM → garbled transcripts → hallucination.

**Confidence:** Needs runtime verification (inspect actual `frame.sample_rate` on a live call). **Recommended fix:** Assert/resample inbound frames to the declared rate, or derive the Deepgram rate from the first received frame.

---

### 🟡 #8 — RAG prompt instructs the model to "prioritize" retrieved chunks

**File:** `backend/modules/ai/knowledge_context.py:12` — config `KNOWLEDGE_MIN_SIMILARITY_SCORE=0.75`, `KNOWLEDGE_RETRIEVAL_TOP_K=10`

The injection template tells GPT to "prioritize this when answering." If retrieval returns loosely-related chunks, the model is *instructed* to prioritize them → confident wrong answers.

**Recommended fix:** Tighten similarity threshold / lower top_k if knowledge answers drift; soften the template wording.

---

### 🟡 #9 — `OPENAI_MAX_TOKENS = 320` can truncate replies

**File:** `backend/config/settings.py:128`

Not a hallucination, but a `finish_reason=length` reply is spoken truncated mid-sentence. Quality nit.

---

## Recommended Fix Order

1. **Revert `PHONE_CALL_BARGE_IN_ENABLED` to `False`** — clear regression that undid a shipped client fix. (#1)
2. **Check the live `.env`** for `DEEPGRAM_PHONE_ENDPOINTING_MS`; set to `1200`. (#5)
3. **Raise `BARGE_IN_PARTIAL_MIN_CHARS`** to ~12–15. (#2)
4. **Add self-echo text suppression** — drop user FINALs that near-match the agent's last utterance. (#3)
5. **Add a confidence floor** on FINAL transcripts. (#4)

## What's Working Well

- System prompt construction (`prompts.py`) — concise, voice-appropriate, safe missing-key handling.
- Conversation memory windowing and Redis TTL hygiene (`memory.py`).
- LLM retry / timeout / recovery layering (`orchestrator.py`, `recovery.py`).
- Booking handler running before GPT (verified calendar/email only).

## Notes / Caveats

- Findings #1–#4, #6, #8, #9 are verified from source and git history.
- #5 depends on the deployed `.env` (verify live value).
- #7 requires a live call to confirm the actual inbound sample rate.

---

# Appendix A — Intended Agent Flows (and where they break)

There are **two distinct "flows" running in parallel**, wrapped by a call lifecycle. They are easy to conflate, but the distinction is the whole point: the reported bugs live in the *mechanical turn-taking layer*, **upstream** of every hallucination defense in the *conversational layer*.

## A.1 — Call lifecycle (outer wrapper)

`agent_runner.py` → `orchestrator.run()`

```
originate call → create LiveKit room → agent joins (STT + TTS sessions open)
   → WAIT for human/SIP participant to actually join   (_await_human_then_open)
   → PHONE_OPENING_DELAY (~0.7s, lets SIP media path route)
   → speak opening line   (barge-in suppressed; any user finals are buffered)
   → start event loop
   → ... conversation ...
   → stop  (idle timeout | hangup webhook | disqualified | branch end | call_complete)
   → finalize_call  (LLM summary + qualification persisted, Redis cleared)
```

## A.2 — Turn-taking state machine (the *mechanical* loop)

`state.py` (`ConversationState`). This is the audio/timing layer — **this is where the bugs live.**

```
LISTENING ──speech_started──▶ USER_SPEAKING ──final transcript──▶ PROCESSING
    ▲                                                                  │
    │                                                            (GPT-4o call)
    └──────────────── speak_done ◀── AI_SPEAKING ◀───────────────────┘
                                          │
              any upstream failure ──▶ RECOVERY ──▶ LISTENING
                                                         │
                                                    ENDED (terminal)
```

**Intended invariant:** while in `AI_SPEAKING`, the agent must not treat its own audio as a user turn, and barge-in must fire only on a *genuine* human interruption.

**This is exactly the invariant that #1, #2, #3 break** — PSTN echo re-enters as `USER_SPEAKING` / `PROCESSING`, and barge-in fires on noise/echo while the agent is still speaking.

## A.3 — Playbook / script flow (the *conversational* path)

`conversation_flow.py` (`ConversationFlowState`). Content progression, independent of the audio states above.

```
IDENTITY ──▶ PITCH ──▶ QUALIFY ──▶ BOOK ──▶ CLOSE
(confirm     (one-line  (BANT/      (offer    (goodbye only after
 right       value      MEDDICC,    verified  BOOK done AND user
 person)     prop)      1 Q/turn)   slots)    acknowledges close)
```

Purpose: stop the agent from looping (re-asking identity, re-pitching) and prevent booking hallucinations (`booking_truth_block`, `sanitize_hallucinated_claims`). Stages are inferred from transcript history + regex.

## A.4 — Per-turn pipeline (what runs inside `PROCESSING`)

`service.respond_turn` — fixed order, every user turn:

```
booking handler (calendar/email — runs BEFORE GPT; can short-circuit the turn)
  → qualification.ingest_user_turn
  → update flow stage
  → playbook branch eval (persona/objective switches)
  → objection match → inject instruction block
  → render system prompt (persona + qual block + flow block + booking-truth block)
  → RAG augment (prepend retrieved knowledge to the user message)
  → GPT-4o (streamed, collected)
  → sanitize hallucinated booking claims (only when booking phase != idle)
  → persist (Redis history + Postgres rows)
  → check disqualified / branch_end / call_complete → maybe speak-and-stop
  → TTS speak reply
```

## A.5 — Why the defenses don't help the reported symptoms

The design has **three layers of hallucination defense** (booking-truth block, claim sanitizer, RAG grounding) plus a flow tracker against repetition. **All of them assume the input to `PROCESSING` is real human speech.**

The reported symptoms originate *upstream* of all that protection, at the audio boundary:

- **"Interrupts itself / the user"** = barge-in firing wrongly during `AI_SPEAKING` → issues **#1, #2, #5**.
- **"Random answers mid-conversation"** = echo/noise entering as a legitimate `final` → a full, faithful pass through the well-built per-turn pipeline, which dutifully answers garbage → issues **#3, #4**.

**Conclusion:** prompt/flow tuning cannot fix this. The break is at the audio turn-taking layer (A.2), before the conversational flow (A.3/A.4) ever sees the turn. Fix the audio boundary first (#1 → #2 → #5 → #3 → #4), then re-evaluate.

---

# Appendix B — Reconciliation with Client PRD (`Aifficient_MVP_Plan`)

Cross-checking the findings against the client's MVP Development Plan changes the framing of one finding materially, and raises the stakes on two others.

## B.1 — Barge-in is a CONTRACTUAL deliverable (reframes #1)

The PRD explicitly lists barge-in as a required feature, twice:

- **Tech stack / Deepgram:** *"Speech-to-text — real-time transcription with 97%+ accuracy, **barge-in detection**."*
- **Phase 1, Task 8:** *"Deepgram STT integration — real-time transcription, **barge-in detection**."*
- **Phase 1, Task 11:** *"**Interruption/barge-in handling**, AI fallback/recovery logic."*
- **MVP delivery:** *"AI agents call prospects in real time, **hold natural conversations**, handle objections…"*

**Implication:** The prospect *must* be able to interrupt the agent mid-sentence. So the last commit flipping `PHONE_CALL_BARGE_IN_ENABLED` to `True` was moving **toward** the PRD requirement — the intent was correct. The defect is that barge-in is **not robust**: it fires on PSTN echo / line noise / 2-char fragments.

This creates a real tension:

| Option | Effect | PRD compliance |
|--------|--------|----------------|
| `PHONE_CALL_BARGE_IN_ENABLED = False` (prior "client bugfix") | Agent cannot be interrupted — robotic, talks over the prospect's "stop" | ❌ Fails "natural conversations" / "barge-in" |
| `= True` with no echo/noise guards (current) | Agent interrupts itself on echo | ❌ Fails "natural conversations" (the reported bug) |
| `= True` **+ robust gating** (recommended) | Real interruptions work; echo/noise rejected | ✅ Meets the deliverable |

**Revised recommendation for #1:** Disabling the flag is a valid *emergency stopgap* to stabilize a pilot demo, but it is **not** the PRD-compliant end state. The correct fix is to keep barge-in enabled and make it robust:

1. Raise `BARGE_IN_PARTIAL_MIN_CHARS` to ~12–15 (#2).
2. Add a confidence floor on transcripts (#4).
3. Add self-echo / last-utterance suppression (#3).
4. Ideally add acoustic echo cancellation (AEC) on the inbound SIP leg — the only complete fix, and the one the PRD's quality bar implicitly requires.

## B.2 — "97%+ STT accuracy" is a stated spec → elevates #7 and #3

The PRD commits to *"97%+ accuracy"* transcription. Two findings directly threaten that number:

- **#7 (sample-rate mismatch):** if inbound SIP audio is not the declared 48 kHz, Deepgram accuracy collapses far below 97%. This is now a **spec-compliance** item, not just a latent risk — must be verified on a live call.
- **#3 (echo as transcript):** transcribing the agent's own voice is, by definition, accuracy-destroying. Counts against the same bar.

## B.3 — "Sub-200 ms latency" vs. endpointing (context for #5)

The PRD targets *"sub-200ms latency calls"* (LiveKit transport) and *"<500ms"* TTS. This explains *why* endpointing was tuned aggressively (the `.env.example` 750 ms vs. code 1200 ms in #5): someone was chasing responsiveness. The trade-off is explicit:

- Shorter endpointing → snappier turn-taking, but the agent cuts off prospects on natural pauses.
- Longer endpointing (1200 ms) → no mid-sentence cutoffs, slightly slower hand-off.

Note that LiveKit's "sub-200 ms" is **transport** latency, not conversational turn latency; it should not be conflated with the Deepgram endpointing window. Recommendation: keep phone endpointing at 1200 ms (turn quality matters more than 800 ms of hand-off speed for a sales call) and pursue latency in TTS/LLM time-to-first-token instead.

## B.4 — PRD voice deliverables vs. implementation (coverage check)

| PRD Phase 1 deliverable | Status in code | Note |
|-------------------------|----------------|------|
| LiveKit room mgmt for outbound | ✅ Present | `livekit/`, `agent_runner.py` |
| ElevenLabs TTS streaming | ✅ Present | `tts/streamer.py` |
| Deepgram STT + barge-in detection | ⚠️ Present but not robust | findings #1–#4 |
| GPT-4o engine + prompt/playbook config | ✅ Present | `ai/service.py`, `prompts.py`, playbook module |
| Twilio PSTN outbound | ✅ Present | `telephony/` |
| Interruption/barge-in + fallback/recovery | ⚠️ Recovery solid; barge-in defective | `recovery.py` good; barge-in per above |
| Playbook model (BANT/MEDDICC) + branching | ✅ Present | `qualification.py`, `playbook/branches.py` |
| Objection handling | ✅ Present | `playbook/objections.py` |

**Bottom line:** The implementation *covers* every PRD voice deliverable; the gap is **quality/robustness of barge-in**, which is exactly the user-reported symptom and the one feature the PRD calls out by name. The fix path in §B.1 is what makes the existing implementation actually meet the deliverable rather than nominally check the box.

---

# Appendix C — Fixes Applied (2026-06-22)

Implemented in this change set. All affected-area tests pass (51/51); no new
failures introduced anywhere in the suite.

## C.1 — Configuration sanity (`config/settings.py`, `.env.example`)

| Setting | Before | After | Why |
|---------|--------|-------|-----|
| `BARGE_IN_PARTIAL_MIN_CHARS` | 2 | **15** | 2 chars treated noise/echo fragments as speech and cut the agent off; 15 (~3-4 words) requires real intent (#2) |
| `BARGE_IN_COOLDOWN_MS` | 250 | **500** | Stop a single burst / its echo tail from double-triggering |
| `OPENAI_TEMPERATURE` | 0.4 | **0.3** | More deterministic, less prone to inventing facts (#9-adjacent) |
| `OPENAI_MAX_TOKENS` | 320 | **400** | Headroom so a reply isn't cut mid-word on voice |
| `DEEPGRAM_PHONE_ENDPOINTING_MS` (`.env.example`) | 750 | **1200** | 750 ms cut callers off on natural pauses (#5) |
| `DEEPGRAM_PHONE_UTTERANCE_END_MS` (`.env.example`) | 1750 | **2500** | Match tested code default |
| `STT_MIN_CONFIDENCE` | *(new)* | **0.4** | Drop near-garbage FINALs before they reach GPT (#4) |
| `STT_ECHO_SIMILARITY_THRESHOLD` | *(new)* | **0.82** | Threshold for the echo filter (#3) |

`PHONE_CALL_BARGE_IN_ENABLED` left at `True` (PRD-required) — now safe because
false triggers are suppressed upstream by the filters below.

## C.2 — Echo / self-utterance suppression (`modules/ai/orchestrator.py`) — fixes #3

- New `_normalize_for_echo()` + `_is_echo_of()` (3 signals: fragment
  containment, sequence similarity, token containment).
- Orchestrator records each spoken utterance into a bounded
  `recent_agent_texts` deque.
- FINAL transcripts that match a recent agent line are **dropped** before
  reaching GPT (the root-cause fix for "random answers" / hallucination /
  feedback loops). A direct *question* from the prospect is never dropped,
  even if it reuses the agent's words.
- The PARTIAL barge-in path drops echo too, so the agent can't interrupt
  itself.

## C.3 — Transcript confidence gate (`orchestrator.py`) — fixes #4

FINAL transcripts below `STT_MIN_CONFIDENCE` are dropped (logged as
`STT_LOW_CONFIDENCE_DROPPED`). Catches line noise that the echo filter (text
match) can't.

## C.4 — Barge-in architecture (`orchestrator.py`)

Resolved the architectural contradiction found during the fix: on phone calls
`_safe_speak` blocked the event loop for the whole utterance, so barge-in
could **never** fire mid-utterance — making `PHONE_CALL_BARGE_IN_ENABLED` a
no-op on phone.

- The blocking now applies **only when barge-in is disabled** (preserves
  today's safe behavior for that config; enables real barge-in when opted in).
- On phone calls the agent no longer barges in on a bare VAD `SpeechStarted`
  (no text → can't be echo-vetted); it waits for the first text-bearing
  PARTIAL, which the echo filter *can* check. Browser rooms keep the faster
  `SpeechStarted` path.

## C.5 — Prompt guardrails (`modules/ai/prompts.py`)

- Added a `_GLOBAL_GUARDRAILS` block appended **last** to every rendered
  system prompt (persona *and* custom playbook prompts), so it overrides
  conflicting instructions. It states the anti-hallucination rules plainly:
  only assert facts from provided context/knowledge; never claim a booking/
  email unless the system confirmed it; one question per turn; ask the caller
  to repeat rather than guess.
- Fixed a conflicting per-turn rule in `outbound_sdr` that read like a
  whole-call script ("Greet warmly, confirm…, then state the value prop") and
  caused re-greeting; reworded to defer turn-by-turn progression to the flow
  block.

## C.6 — Test maintenance

- `test_deepgram_endpointing_unit`: the "conservative" assertion still required
  the **aggressive** 700–800 ms value (the bug); updated to the correct
  1000–1500 ms range, and to assert phone > browser.
- `scripts/test_barge_in_unit`: the `_FakeAIService` double predated the
  booking-handler / `call_complete` features (missing `get_last_assistant_text`
  and result fields) — updated. Partial-barge-in tests used a 7-char partial
  contradicting their own "Long PARTIAL" docstring; updated to a realistic
  interruption phrase consistent with the new 15-char threshold.

## C.7 — Action items left for the operator (not auto-applied)

The deployed `backend/.env` overrides several of these and was **not** edited
(it's environment-specific and may differ from prod):

- `PHONE_CALL_BARGE_IN_ENABLED=false` — **barge-in is currently OFF in this
  environment** (violates the PRD). Now safe to set `true` to meet the
  deliverable; validate on a test call first.
- `OPENAI_TEMPERATURE=0.4` → set `0.3`.
- `OPENAI_MAX_TOKENS=320` → set `400`.
- Confirm `DEEPGRAM_PHONE_ENDPOINTING_MS` is unset or `1200` (not 750).

## C.8 — Recommended follow-up (not in this change set)

**Acoustic echo cancellation (AEC)** on the inbound SIP leg is the only
*complete* fix for PSTN echo. The text/confidence filters here are robust and
sufficient for the pilot, but a bare VAD `SpeechStarted` on a real call still
cannot be echo-vetted without AEC — which is why phone barge-in is currently
driven by text-bearing partials. AEC was not in the MVP plan's budget; flag it
for Phase 2.

---

# Appendix D — BookingHandler defect (from real call `call-a93db1f7`)

A real call transcript surfaced a **separate** defect in the booking flow —
unrelated to the echo/barge-in work above. The call qualified cleanly (turns
1–11, real GPT) then **deadlocked** once the `BookingHandler` took over (all
later turns have `latency_ms:0, tokens:0` = no GPT, pure handler).

## D.1 — Root causes

1. **GPT invented slot times.** GPT offered *"tomorrow at 10 AM or 2 PM"*;
   the real calendar had *"5:00 / 5:30 PM today."* GPT has no calendar access —
   the personas literally told it to *"offer two concrete slots."*
2. **Contradictory handoff.** GPT said *"Let's go with 10 AM tomorrow, I'll
   send the invite"* (sounds booked), then the handler restarted with *"What
   date and time works best?"*
3. **`SUGGESTING` dropped a directive.** *"You can pick the earliest"* was
   discarded (handler only acted on `type=="specific"`) and reset the flow.
4. **Infinite loop / deadlock.** `_handle_asking_time` had no attempt counter
   and no escalation: it replied *"I didn't quite catch that. What day and time
   would you like to meet?"* **verbatim 5×**, even when the prospect asked
   *"Can you tell me what day and time are available?"* (a request **for**
   options).

## D.2 — Fixes applied

| Fix | Change | Location |
|-----|--------|----------|
| A | Loop-breaker in `ASKING_TIME`: attempt counter → after retries, **offer real slots**; after 4 unparseable turns, escalate to `PHASE_FAILED` ("our team will follow up"). | `booking_handler.py` `_handle_asking_time`, `booking_state.py` (`asking_time_attempts`) |
| B | `SUGGESTING` honors deferral: *"you pick / earliest / anytime"* books the earliest offered slot. `_handle_confirming` treats deferral as confirmation. | `booking_handler.py` |
| C | GPT no longer states specific times. Personas reworded; a global guardrail forbids stating dates/times; the booking-truth block aligned. Real slots come only from the scheduling system. | `prompts.py`, `conversation_flow.py` |
| D | Availability questions (*"what's available", "can you repeat the options"*) surface real slots / re-offer, instead of "I didn't catch that". New `_wants_options()` / `_is_deferral()` detectors. | `booking_handler.py` |

## D.3 — Validation

- New deterministic regression tests (`test_booking_workflow_fixes.py`) assert
  the detectors classify every phrase from the failing call, that
  `ASKING_TIME` escalates instead of looping, that an availability question
  fetches real slots, and that `SUGGESTING` deferral books the earliest slot.
- Affected suites pass; the only remaining failures in the booking/calendar
  test files are **pre-existing time-based test rot** (hardcoded past dates →
  *"That time has already passed"*) and a stale `call_complete` expectation —
  identical on the clean tree, not caused by these changes. Recommend a
  separate cleanup pass to make those tests date-relative.

---

# Appendix E — Second call (`call-a93db1f7-754f43`): follow-up booking fixes

A call recorded *after* the Appendix D fixes deployed confirmed the loop and
slot-hallucination were gone (GPT said *"I'll find a time and get back to you"*
— no invented slots; the loop-breaker offered a real slot after one retry). It
surfaced three remaining booking bugs, now fixed.

## E.1 — Bugs found

1. **🔴 Midnight auto-book.** *"Twenty fifth"* (date, no time) → booked
   *"12:00 AM, June 25"* and claimed the invite was sent. A date with no
   time-of-day was parsed as midnight and booked.
2. **🔴 `CONFIRMING` ignored availability questions.** While confirming a slot,
   *"What date and time are available?"* reset the flow instead of re-offering.
   (Gap in the Appendix D fix — `_wants_options` was wired into `ASKING_TIME`
   and `SUGGESTING` but not `CONFIRMING`.)
3. **🟠 Imminent slot offered then rejected.** Offered *"5:30 PM"*, prospect
   said yes, agent replied *"That time has already passed"* — slot generation
   rounded up to the next 30-min mark after *now* with **no lead-time buffer**,
   so an end-of-day slot lapsed mid-conversation (amplified by timezone).

## E.2 — Fixes applied

| # | Fix | Location |
|---|-----|----------|
| 1 | Date-only input (parsed as midnight) now offers that day's **real slots** instead of booking. Guard added at the single booking choke point `_check_and_book_or_suggest`, so every path is covered; `_pick_and_confirm` now takes a `target_date`. | `booking_handler.py` |
| 2 | `_handle_confirming` handles `_wants_options` (re-states the offered slot) and `_is_deferral` (confirms it). | `booking_handler.py` |
| 3 | New `CALENDAR_MIN_LEAD_MINUTES` (default 30) — slots starting within the buffer are not offered. | `config/settings.py`, `calendar/service.py` |

## E.3 — Validation

- New regressions (`test_booking_workflow_fixes.py`): date-only offers slots and
  never books midnight; `CONFIRMING` re-offers on an availability question.
- `test_late_afternoon_returns_one_slot` updated — it asserted a slot offered
  **1 minute** away (the exact bug #3); now respects the lead buffer.
- Zero net new failures vs. the committed baseline; the 14 remaining
  booking/calendar failures are the pre-existing date-rot set (§D.3).

## E.4 — Still to verify on a live call

- The agent now offers concrete slots for a named date and applies a 30-min
  lead buffer — confirm timezone resolution is correct for the pilot's leads
  (the "5:30 PM" edge was timezone-amplified).
- Confirm a calendar invite **email** is actually sent for leads with no
  `lead_email` in metadata (the call claimed an invite was sent; metadata had
  `lead_id: null`).

---

# Appendix F — LiveKit research, prompt de-duplication, handoff validation

A veteran-level pass: verify against the *installed* LiveKit version and docs
(not assumptions), clean the prompt of conflicting/duplicated rules, and
validate the handoffs lose no state.

## F.1 — LiveKit findings (installed: `livekit==0.21.0`, on LiveKit **Cloud**)

- **Correction to earlier finding #7 (sample rate):** NOT a bug. The installed
  `rtc.AudioStream(track, sample_rate=48000, …)` **defaults to resampling to
  48 kHz** (Sox via `rtc.AudioResampler`), which matches what we declare to
  Deepgram. PSTN 8 kHz content is upsampled cleanly. No mismatch. *(Verified by
  introspecting the installed constructor signature.)*
- **Proper echo fix is available to us now.** We're on **LiveKit Cloud**
  (`*.livekit.cloud`), and the installed `AudioStream` already accepts
  `noise_cancellation=NoiseCancellationOptions(module_id, options)`. LiveKit
  Cloud ships enhanced inbound noise/echo cancellation (Krisp / ai-coustics /
  BVC). WebRTC client-side AEC does **not** apply to telephony (no browser),
  so Cloud NC is the right mechanism. This is a more robust fix for PSTN echo
  than the text-similarity filter and would let us relax that filter later.
  → **Recommended spike** (touches the live audio path, so verify on a branch;
  needs the correct `module_id`, likely via `livekit-plugins-noise-cancellation`).
- **`rtc.apm.AudioProcessingModule` (WebRTC AEC) exists** in 0.21.0 too — a
  self-hosted-style option, but it needs the far-end (TTS) reference wired in;
  more work than Cloud NC and unnecessary while we're on Cloud.
- **Version gap:** 0.21.0 vs current 1.1.x. The 1.x line matures NC + adds the
  model-based turn-detector and adaptive interruption. A major-version upgrade
  is a **planned Phase-2 item**, not an emergency (breaking changes; the pilot
  is stable on 0.21.0).
- **Barge-in approach validated:** LiveKit's own guidance ("keep turn detection
  active during playback; cancel TTS and hand back immediately") and issue
  **#4183** ("interruption dropped when blocking sync logic runs during TTS")
  confirm the round-1 fix (don't block the event loop during phone playout when
  barge-in is enabled) is correct.

## F.2 — Prompt de-duplication (clean rules, not stacked overrides)

The assembled system prompt had each universal rule stated **2–3×** across the
persona, qualification block, flow block, booking-truth block, and the global
guardrails — and the guardrail header said *"override anything above that
conflicts"*, which admits conflict instead of removing it.

Refactored so **each rule appears once at the right altitude**:

- **Persona** keeps only persona-specific behavior (role, objective, confirm-
  the-person, acknowledge objections, offer to set up a meeting). Removed the
  duplicated voice-format, "state no times", "one clarifying question", and the
  redundant closing line.
- **Qualification / flow blocks** no longer repeat "one question per turn".
- **Booking-truth block** keeps only runtime status (booked? email sent?); the
  "don't state times" rule now lives once in the global block.
- **Global block** reworded `GROUND RULES (override anything above…)` →
  `GLOBAL RULES (these apply on every turn)` — authoritative, not adversarial.

Result: **787 → 623 tokens** (~21% lighter on every turn → lower latency/cost),
no contradictions, no override-stacking. Behavior preserved (every rule still
present, once).

## F.3 — Handoff validation (no state lost)

- **Opening → event loop:** opening completes (and flushes buffered turns)
  before the loop starts; the opening's own echo is recorded and dropped.
- **GPT ↔ BookingHandler:** booking-consumed turns still persist user+assistant
  history via `record_handler_turn`.
- **Terminal lines** (disqualified / branch-end / call-complete) `await` full
  playout before `stop()` — the goodbye never truncates.
- **Barge-in:** interrupted partial replies are not persisted as if spoken; the
  interrupting user turn is processed next. Echo FINALs are filtered so they
  can't masquerade as interruptions.

## F.4 — Recommendations (not yet actioned)

1. **Spike LiveKit Cloud noise/echo cancellation** on the inbound STT
   `AudioStream` (F.1). Highest-leverage real fix for PSTN echo; we already pay
   for it. Verify `module_id` and audio quality on a branch.
2. **Plan the `livekit` 0.21 → 1.x upgrade** for Phase 2 (turn-detector model,
   adaptive interruption, matured NC).
3. **Date-relative test cleanup** for the pre-existing booking/calendar test rot
   (§D.3) so the suite is green and trustworthy.

> Note: the LiveKit Cloud noise-cancellation spike (Appendix G) and the native
> turn-detection work live on separate branches, not on the fix branch.

---

# Appendix H — Third call (`call-a93db1f7-65f33e14fe`): repetition + 5:30 AM

The user asked whether the repetition was caused by the agent generating audio
multiple times for lack of native TTS cancellation. **Verdict: half right.**

- **Right:** we have no LiveKit-*native* turn detection/interruption — we
  hand-roll it, and on phone with barge-in off, `_safe_speak` blocks until the
  line finishes, so the agent can't be interrupted. That's the native-
  interruption gap (the `livekit` 1.x upgrade fixes it; its own branch).
- **Not the cause here:** the repeated *"I don't see any openings today"* was
  **not** overlapping/duplicated audio. Evidence: two separate turns 6s apart,
  each `latency_ms: 0` (BookingHandler, no LLM), one audio each
  (`_cleanup_speak_task` serializes; phone-block prevents overlap). It was a
  **booking-logic** loop.

## H.1 — Bugs fixed (booking logic)

1. **Repeated "no openings today".** The call was after 6 PM IST (work window
   closed), so today had no slots — and the handler **kept re-checking today**
   on every vague reply. Fix: `_pick_and_confirm` now **looks ahead** (up to
   `CALENDAR_SLOTS_LOOKAHEAD_DAYS`) to the next day with availability and offers
   those; only if the whole window is empty does it ask for a day.
2. **"Tomorrow" booked 5:30 AM (June 23).** A date with no time was parsed as
   **00:00 UTC = 5:30 AM IST**, which the round-3 local-midnight check missed.
   Fix: the slot extractor now returns **`has_time`** — true only when the
   prospect stated a clock time. A bare day (`has_time=False`) offers that day's
   real slots instead of booking. `_capture_slot_hint` only stashes a slot when
   `has_time`, so a bare date can't auto-book later.

## H.2 — A false start, caught by tests

I first added a UTC-midnight backstop to `_is_date_only` — which **regressed
PST**: a legitimate **4 PM PST** slot *is* UTC-midnight and got misread as a
bare date (`test_pst_late_afternoon_uses_pst_date_not_utc_date`). Reverted to
**local-midnight only**; `has_time` is the correct primary signal and needs no
UTC heuristic. Lesson: timezone "midnight" heuristics are ambiguous — the
explicit `has_time` flag is the right mechanism.

## H.3 — Validation

- New regressions: date-only via `has_time=False` (UTC-midnight in IST) offers
  slots and never books 5:30 AM; `_pick_and_confirm` looks ahead when today is
  empty and offers the next day.
- Full suite back to the **16 pre-existing date-rot failures** — zero net new
  failures; barge-in/interruption/orchestrator suites all pass.
