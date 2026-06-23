# ADR 0002 — Adopt the LiveKit Agents framework for the voice pipeline

- **Status:** Proposed — 2026-06-23
- **Deciders:** Engineering (voice agent)
- **Related:** [ADR 0001](./0001-llm-tools-over-regex-intent-routing.md),
  `docs/specs/livekit-agents-migration-spec.md`, the parked
  `spike/livekit-noise-cancellation` branch, `SESSION_HANDOFF_2026-06-22.md` §8 (LiveKit research)

## Context

The voice agent runs on the **raw `livekit.rtc` SDK, pinned `0.21.0`**, with a
**hand-rolled** real-time layer:
- `modules/livekit/transport.py` — manual `rtc.Room`, audio source/track, frame pump.
- `modules/ai/orchestrator.py` — hand-rolled turn-taking, barge-in, a text-similarity
  **echo filter** (`_is_echo_of`), confidence gate, a conversation state machine.
- `modules/stt/`, `modules/tts/` — manual Deepgram / ElevenLabs streaming.

Two classes of problem remain after the booking re-architecture (ADR 0001, now
live-validated):

1. **No native turn detection / interruption.** Barge-in is hand-rolled and was disabled
   in production (`PHONE_CALL_BARGE_IN_ENABLED`); the agent talks over the user / can't be
   interrupted cleanly. There is no VAD and no model-based end-of-turn detection.
2. **No PSTN echo/noise cancellation.** The agent transcribes its own voice; the current
   mitigation is a text-similarity filter, not real audio cancellation.

These are exactly the problems the **LiveKit Agents framework** solves natively:
`AgentSession` owns the STT→LLM→TTS pipeline with a **Silero VAD** plugin, a **model-based
turn detector** (`turn_detector.MultilingualModel`) or STT-endpointing turn detection,
adaptive **interruption**, and built-in **noise cancellation** (Krisp/BVC / ai-coustics).
It is also the framework LiveKit builds tool-calling agents around (`@function_tool`).

## Decision

**Rebuild the real-time voice layer on the LiveKit Agents framework (`AgentSession`),
upgrading `livekit` `0.21.x → 1.x` and adding the official plugins. Retire the hand-rolled
transport / turn-taking / barge-in / echo-filter code. Reuse the validated booking and
compliance *logic* (ADR 0001) by exposing it as framework `@function_tool`s.**

- **Turn-taking / interruption** → `AgentSession` + `silero.VAD` + turn detection
  (model-based or STT-endpointing). Replaces the hand-rolled barge-in + echo filter.
- **Audio cancellation** → framework `noise_cancellation` on the room audio input
  (telephony/BVC variant for SIP).
- **STT / LLM / TTS** → `livekit-plugins-deepgram`, `-openai`, `-elevenlabs`.
- **Booking / compliance** → `BookingToolExecutor` + `compliance.py` are service-layer and
  **reused unchanged**; only the *orchestration wrapper* changes — the tools become
  `@function_tool` methods on the `Agent`, and the compliance tripwire becomes a session hook.
- **Telephony** → keep the existing LiveKit SIP dispatch; the agent joins the room as the
  `AgentSession` participant instead of the hand-rolled `rtc.Room` client.
- **Run the agent as a SEPARATE service** (LiveKit's intended worker model:
  `agents.cli.run_app`) with its **own venv + `requirements-agent.txt`**, NOT embedded in the
  FastAPI backend. The backend and agent share infra (Postgres, Redis) and the **openai-free
  shared modules** (`calendar/service.py`, `ai/booking_state.py`, `ai/compliance.py`, the
  `BookingToolExecutor`, settings, models) — but **never the same interpreter**. The agent's LLM
  is `livekit-plugins-openai`, so `openai_client.py` (and the conflicting `openai`/`numpy`/
  `protobuf` upgrades) stay isolated to the agent service and do not touch the backend's pins.
  Verified (2026-06-23): the shared modules import none of the conflict packages.

## Rationale

- Native turn detection + VAD + adaptive interruption is the **only** real fix for the
  "can't interrupt / talks over the user" problem; it cannot be retrofitted cleanly onto the
  raw `rtc` loop (the turn detector is coupled to `AgentSession`).
- Real noise cancellation replaces the text-similarity echo hack.
- It is the **industry-standard, vendor-supported** path and composes with ADR 0001
  (the booking tools become first-class framework tools).
- Less hand-rolled real-time code to maintain (delete transport/barge-in/echo logic).

## Consequences

**Positive:** native interruption, VAD, real echo/NC, less bespoke code, vendor-supported
upgrade path, tool-calling is first-class.

**Negative / risk:**
- **Large rewrite** of the most critical (live-call) layer + **full re-validation** on real
  PSTN calls. Big-bang is unacceptable → must be **phased behind validation** (spec).
- **Breaking changes** `livekit 0.21 → 1.x` (transport, egress/recording, SIP APIs).
- **New dependency tree** (`livekit-agents` + ~6 plugins) — needs approval (rule 6) and a
  **Python 3.13.11 compatibility check** before adoption (rule 3); pin exact versions.
  *Isolated to the agent service's own venv (`requirements-agent.txt`), so it does NOT
  conflict with the backend's pins — this is the main reason the separate-service split below
  is part of the decision rather than an afterthought.*
- Re-homes the *just-validated* ADR-0001 booking flow — must prove parity via the existing
  e2e replays before cutover.

**Migration:** phased, behind a flag / parallel entrypoint, current stack stays the default
until the Agents pipeline is validated on live calls. Detailed in the spec.

## Alternatives considered

1. **Bare `0.21 → 1.x` bump, keep hand-rolled loop** (the "minimal" option; enables Cloud BVC
   noise cancellation only). **Rejected as the goal** — it does *not* provide turn
   detection/VAD, which is the primary ask. May still be a useful intermediate step.
2. **Bolt Silero VAD + turn-detector onto the raw `rtc` loop without `AgentSession`.**
   Rejected: the model-based turn detector is designed around the session; this re-implements
   the framework badly and stays bespoke.
3. **Status quo + keep tuning hand-rolled barge-in.** Rejected: cannot tune rigidity into a
   real turn detector (handoff §6); the interruption gap is structural.

## Open questions (resolve in the spec, before code)

- **Python 3.13 support** for `livekit-agents` 1.x + all plugins — verify and pin, or decide
  the supported interpreter. **Hard prerequisite.**
- Turn detection: model-based `MultilingualModel` vs Deepgram STT-endpointing (`flux`) — pick
  per latency/accuracy on telephony audio.
- Recording/egress and SIP code paths under 1.x — what breaks, what's the regression set.
- Branch + phasing (base off `feat/booking-llm-tools` to inherit the validated executor).
