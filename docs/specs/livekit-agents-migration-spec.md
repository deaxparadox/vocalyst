# Spec — Migrate the voice pipeline to the LiveKit Agents framework

**Status:** Draft for review — 2026-06-23 (NO code until approved)
**Implements:** [ADR 0002](../adr/0002-adopt-livekit-agents-framework.md)
**Working branch:** `feat/livekit-agents-upgrade` (base: `feat/booking-llm-tools` @ `0409ffd`,
to inherit the validated `BookingToolExecutor` + `compliance.py` + tool loop)

## 0. Verified facts (2026-06-23, local `venv/alex-backend`, Python 3.13.11)

- **Python 3.13.11 is supported** — `pip install --dry-run` of `livekit-agents==1.6.3` +
  all six plugins resolved cleanly (exit 0).
- **Target pins** (from the dry-run): `livekit-agents==1.6.3`, `livekit==1.1.9`,
  `livekit-protocol==1.1.17`, `livekit-plugins-{deepgram,openai,elevenlabs,silero,turn-detector}==1.6.3`,
  `livekit-plugins-noise-cancellation==0.2.5`.
- **Transitive upgrades** (`openai==2.43.0`, `numpy==2.5.0`, `protobuf==6.x`, `transformers`,
  `onnxruntime`, `av`) — these would clash with the backend's pins **only if shared in one
  interpreter**. They are **not**, because the agent runs as a **separate service with its own
  venv** (§1.1). Verified (2026-06-23): the shared, openai-free modules
  (`calendar/service.py`, `ai/booking_state.py`, `ai/compliance.py`, the `BookingToolExecutor`,
  settings, models) import **none** of the conflict packages, so the backend keeps its pins
  untouched. The agent's LLM is `livekit-plugins-openai`, not our `openai_client.py`.
  → Phase 1 shrinks to: *does the agent venv (`livekit-agents` + plugins + the shared modules'
  deps — mainly a compatible `pydantic` 2.x, `sqlalchemy`, `redis`, `google-api-python-client`,
  `structlog`) resolve cleanly?* Much smaller than reconciling the whole backend tree.

## 0a. Validation log
- **Phase 1 (deps):** ✅ `requirements-agent.txt` clean-room resolved + installed on Py 3.13.11;
  all shared modules import under `venv/alex-agent`. Backend untouched.
- **Phase 2 (spike):** ✅ live `console` run — native turn detection (turn-detector-v1) + VAD +
  interruption + AEC validated; interruption sensitivity tuned (VAD activation 0.3).
- **Phase 3 (booking):** ✅ **end-to-end booking proved** (console, real calendar, 2026-06-23):
  `check_availability` → real slots (correct date/tz) → `book_meeting` → real Google Calendar
  event + Meet link + confirmation email → agent confirmed "9:00 AM, June 24". Reused
  `BookingToolExecutor` unchanged. Fixes en route: forwarded server DB; synced
  `GOOGLE_CLIENT_SECRET`; imported full model registry for FK resolution.
- **Phase 3 opt-out:** ✅ validated in console (2026-06-23) — "take me off your list" →
  deterministic DNC line + hangup, no LLM reply (`agent.compliance.opt_out`).
  *Remaining (folded into Phase 4, needs a real call to test):* meeting_status + transcript
  bridge to the AICall row; DNC campaign-outcome suppression.
  *Note:* cloud adaptive-interruption can time out over a laptop link (408) and falls back to
  VAD — re-check on the server.

- **Phase 4a (dispatch):** ✅ **validated on REAL PSTN calls** (2026-06-23). Backend
  `create_dispatch` → worker registered (`aifficient-booking`) → joined real SIP calls →
  interruptible conversation, off-script Q&A, and correct timezone-accurate bookings
  (`MEETING_BOOKED` + Google Calendar event + Meet link + email). Embedded path untouched
  (flag OFF default). Notes: call-page dialer sends no lead email → `no_email` decline is
  expected; a fast hang-up shows `entrypoint did not exit in time` (lifecycle polish, 4c).
- **Phase 4b (dashboard bridge):** built (pending real-call validation) — worker creates the
  AICall row, bridges turns to transcript rows, sets `meeting_status=booked`, and finalizes a
  summary on shutdown.
- **Phase 4c (next):** playbook voice/persona application from dispatch `playbook_id`;
  `RoomInputOptions`→`RoomOptions` deprecation; clean entrypoint exit on disconnect; DNC outcome.

## 1. Goal & non-goals

**Goal:** replace the hand-rolled `rtc` real-time layer with `AgentSession`, gaining **native
VAD + turn detection + adaptive interruption** (fixes "can't interrupt") and **real noise
cancellation** (fixes PSTN echo), while preserving the live-validated ADR-0001 booking
behavior by reusing its service-layer logic as `@function_tool`s.

**Non-goals:** changing the booking *logic* (calendar/validation/compliance — reused as-is);
changing qualification/playbook content; the campaign/CRM layers.

## 2. Success criteria
- Agent can be **interrupted** mid-utterance on a live PSTN call (VAD + turn detection); no
  talking-over; no self-echo transcription (noise cancellation on).
- Booking parity: the three transcript replays (ADR 0001 spec §2) and the validated live flow
  (`...345ffcbe11`) still hold — answers availability with real slots, books the exact offered
  slot in the correct tz, confirms, sets `meeting_status=booked`.
- Opt-out still hard-diverts + ends the call.
- Old (`rtc`) path remains runnable until cutover.

## 3. Target architecture

### 3.1 Deployment topology — agent is a SEPARATE service
```
backend (FastAPI)        agent worker (livekit-agents)        shared infra
  venv/alex-backend          venv-agent                         Postgres
  requirements.txt           requirements-agent.txt             Redis
  own openai pin             livekit-agents 1.6.3 + plugins     LiveKit Cloud
        \                    livekit-plugins-openai (its LLM)
         \__ both import the openai-FREE shared modules __/
            (calendar, booking_state, compliance, BookingToolExecutor, settings, models)
```
- Separate pm2 process for the agent worker (alongside backend / celery / frontend).
- No shared interpreter → backend pins untouched; the heavy/upgraded deps live only in the agent venv.
- Communication: shared Postgres + Redis (calendar integration, transcripts, booking memory,
  `meeting_status`) — the same stores the backend uses, via the shared modules.

```
AgentServer / JobContext  (replaces telephony agent_runner's rtc client)
  AgentSession(
    stt = deepgram.STT(model="nova-3", ...),
    llm = openai.LLM(model="gpt-4o"),
    tts = elevenlabs.TTS(voice=...),
    # VAD: use the BUNDLED Silero (livekit-plugins-silero is deprecated/removed in v2.0).
    # AgentSession defaults to it — no explicit vad= needed.
    turn_handling = TurnHandlingOptions(turn_detection=<MultilingualModel | "stt">),  # DECISION §6
  )
  Agent(instructions=<persona+playbook>, tools=[check_availability, book_meeting, end_call])
  room_options = RoomOptions(audio_input=AudioInputOptions(
      noise_cancellation=<BVC telephony variant>))
```
- **Tools**: thin `@function_tool` wrappers that call the existing `BookingToolExecutor`
  (`check_availability` / `book_meeting`) and signal `end_call`. Zero new booking logic.
- **Compliance**: `detect_compliance_event` runs as a user-turn hook; opt-out ends the session.
- **Persistence/analytics**: keep writing transcripts + `meeting_status` (bridge AgentSession
  events → existing `ConversationMemory`/telephony rows) so dashboards/summaries are unchanged.
- **Retire** after cutover: `modules/livekit/transport.py` (hand-rolled bits), the orchestrator's
  barge-in/echo-filter/state-machine, manual STT/TTS streaming.

## 4. Phased rollout (each phase ends green + reviewed — no big bang)
1. **Agent venv & branch.** Create `requirements-agent.txt` (livekit-agents + plugins + the
   shared modules' deps) and a dedicated venv; confirm it resolves on Python 3.13 and that the
   shared openai-free modules import cleanly under it. Backend `requirements.txt` is untouched.
   (Approval, rule 6.) — *Much smaller than reconciling the backend tree, thanks to §3.1.*
2. **Spike (non-prod):** a standalone `AgentSession` that joins a LiveKit room, echoes STT→LLM→TTS
   with VAD + turn detection + NC — validate interruption on a real call. No booking yet.
3. **Booking tools:** wrap `BookingToolExecutor`/compliance as `@function_tool`s; prove parity
   with the ADR-0001 e2e replays adapted to the agent harness.
4. **Telephony bridge (the highest-risk phase — see §7.1).** Today `TelephonyService.
   initiate_outbound` both dials (room + SIP) AND spawns the agent in-process via
   `CallAgentRunner`/`CallAgentRegistry` (asyncio task in the FastAPI process); webhooks drive
   its lifecycle. Re-wire so: backend keeps dialing + recording/egress; the **agent worker** is
   dispatched to the room (LiveKit agent dispatch) and owns its session lifecycle. Bridge back
   to `ConversationMemory` + telephony rows so analytics/monitor are unchanged. Carefully port
   the in-process coordination: **call stop/hangup, retry-on-no-answer, AMD/voicemail branch,
   status reconciliation/outcome**. Keep the embedded path as default behind a flag.
5. **Live validation** on staging PSTN calls (interruption, echo, booking parity, latency).
6. **Cutover:** make Agents the default; remove the hand-rolled `rtc` path (and ADR-0001
   Increment 3 old-path removal folds in here).

## 4a. Phase 4 design (grounded 2026-06-23)

Verified facts:
- The AICall row is created **inside** the embedded runner (`CallAgentRunner._run` →
  `AIService.start_call`). Dispatching the worker *instead* of the runner means the backend
  must create that row first, or the bridge has nothing to write to.
- Insertion point: `modules/telephony/service.py` `initiate_outbound` step 3 (~line 384, the
  `CallAgentRunner(...)` + `registry.register`).
- Dispatch API (livekit-api 1.1.0, present in both venvs):
  `LiveKitAPI(url, key, secret).agent_dispatch.create_dispatch(CreateAgentDispatchRequest(
  agent_name="aifficient-booking", room=<room>, metadata=<json>))`.

Plan:
1. **Settings:** `LIVEKIT_AGENT_WORKER_ENABLED: bool = False`, `LIVEKIT_AGENT_NAME = "aifficient-booking"`.
2. **Flag branch in `initiate_outbound` step 3:**
   - flag OFF → existing embedded `CallAgentRunner` (unchanged default).
   - flag ON → (a) create the AICall row (`AIService.start_call(call_id=room, persona, framework,
     organization_id, extra_context=_build_agent_context(...))`); (b) `create_dispatch` to the worker
     with metadata = JSON of `{org_id, lead_email, lead_name, timezone, campaign_timezone,
     meeting_duration_minutes, ...}` (matches the worker's `_build_userdata`).
3. **Worker bridge:** subscribe to AgentSession `conversation_item_added`; persist user/assistant
   turns to `ConversationMemory` + AICall transcript rows keyed by `call_id = room`; on a
   `book_meeting` success set `meeting_status=booked` (set_meta). On session end, write the summary.
   (Reuse the backend's persistence helpers; the worker already imports the shared modules.)
4. **Lifecycle:** flag-ON path skips the in-process runner/registry; the worker owns its session
   lifecycle. Keep the existing telephony webhook reconciliation (the call row still exists). Map:
   hangup (worker `end_call`/`aclose` → room close → reconcile), retry/AMD/voicemail (still backend-side).
5. **Deploy** the worker as a pm2 process on the server (explicit dispatch; dormant until the flag).
6. **Validate** on a staging PSTN call (flag ON for a test org), then flip the default; then ADR-0001
   Increment 3 (remove the regex/phase machine) folds in.

Risk: production dial path — all behind `LIVEKIT_AGENT_WORKER_ENABLED` (default off); backend code
changes are validated **on the server** (no local backend venv), via a build → deploy → test-dial loop.

## 5. Testing
- Unit: function-tool wrappers (reuse existing executor tests); compliance hook.
- Integration: AgentSession with mocked plugins → tool calls fire, booking parity.
- Live: staging PSTN matrix — interruption, echo, booking, opt-out, latency vs current.
- Regression: existing backend unit baseline stays green throughout (flagged/parallel).

## 6. Open decisions (resolve before/within the phase that needs them)
- **Turn detection model**: `turn_detector.MultilingualModel` (model-based, higher accuracy) vs
  Deepgram STT-endpointing (`flux`, lower latency) — choose on telephony audio in Phase 2.
- **Dep reconciliation**: is upgrading `openai` to 2.x acceptable for `openai_client.py`, or do
  we isolate? (Phase 1 output.)
- **Noise cancellation variant**: BVC telephony (SIP) vs ai-coustics — Phase 2.
- **Runtime**: `AgentServer` worker model vs current per-call runner under pm2 — Phase 4.

## 7. Risks

### 7.1 Effect on existing functionality (calling, recording, campaigns, analytics)
The agent is currently **embedded in the backend process** (`initiate_outbound` spawns the
orchestrator as an asyncio task via `CallAgentRegistry`). Impact of the split:
- **Unaffected** (store/API-based): SIP dialing, recording/egress, campaigns/scheduling,
  transcripts, `meeting_status`, summaries, frontend monitor — all keep working **iff** the
  agent worker writes to the same Postgres/Redis via the shared modules (it does).
- **Changes**: only the **dial→agent handoff + lifecycle control** (stop, retry, AMD/voicemail,
  reconciliation), which moves from in-process coordination to cross-service (LiveKit dispatch +
  room events). Isolated to Phase 4, behind a flag, embedded path stays default until validated.

| Risk | Mitigation |
|------|-----------|
| Dep upgrades (openai/numpy/protobuf) break existing modules | Phase 1 audit gates everything; reconcile or isolate before any code |
| `livekit 0.21→1.x` breaks SIP/egress/recording | Phase 4 regression set; keep old path until cutover |
| Re-homing regresses the validated booking flow | Reuse executor unchanged; parity via existing e2e replays before cutover |
| Big-bang outage risk on the live layer | Phased behind flag/parallel runner; current stack stays default |
| Latency change from VAD/turn-detector/NC | Measure on staging vs current baseline before cutover |
