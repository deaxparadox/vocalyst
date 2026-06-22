# ADR 0001 — Drive the conversation with LLM + tools; keep deterministic matching only at the edges

- **Status:** Accepted (design phase) — 2026-06-22
- **Deciders:** Engineering (voice agent)
- **Supersedes:** the regex/keyword intent-detection + rigid booking phase machine
- **Related:** `docs/specs/booking-tool-calling-spec.md`, Appendices A–H of `VOICE_AGENT_ISSUES_2026-06-22.md`

## Context

The voice agent qualifies well but breaks at the **booking handoff**. Three real calls showed the same class of failure:

- The booking flow is gated by **regex/keyword intent detection** (`_agent_offered_meeting`, `_CONFIRM_WORDS`, `_regex_booking_intent`) and then a **rigid phase state machine** (`idle → asking_time → confirming → suggesting → booked`) that **fully bypasses the LLM** once entered.
- The gate is brittle and phrasing-dependent. Verified failures: `"schedule"` does not substring-match `"scheduling"`; `"discovery call"` isn't in the trigger list; a bare date `"22"` (answering *"what day works?"*) is detected as neither a confirmation nor booking intent. Result (`call-a93db1f7-fa7ece81ee`): the handler **never engaged** — every turn was the LLM ad-libbing *"I'll find a time… I'll follow up with options"* while no calendar action ever ran.
- The handoff is **binary**: either the LLM is fully in control (and may hallucinate slots / false "booked" claims — the original bug), or the state machine is fully in control (and the agent can't converse freely). When the regex misroutes, the two desync and the call stalls.

We are using a language model precisely because it is good at understanding paraphrase, ASR variance, and multi-intent speech. Using deterministic string matching to decide *conversational* intent fights that strength.

## Decision

**Adopt an LLM + tools (function-calling) architecture for the conversation, and confine deterministic (regex/keyword) matching to two edge roles only.**

1. **The LLM drives the conversation and decides when to act.** It is given a small set of **tools** (function definitions) — `check_availability`, `book_meeting`, `send_confirmation`, etc. It converses naturally and calls a tool when it needs a real-world action or ground truth. There is no regex gate deciding "is this a booking moment" and no separate phase machine bypassing the model.

2. **Deterministic code keeps two jobs, both at the edges:**
   - **Tool-side validation** — inside tool execution: email-format checks, datetime sanity, past-slot rejection, "is this slot real/free" — the deterministic trust boundary that does the real Google Calendar / email work and returns **ground truth** the model must speak from.
   - **Compliance / safety tripwires** — a thin, high-precision guard that hard-diverts on opt-out / DNC ("take me off your list", "stop calling"), abuse/threats, and prompt-injection. These are cases where a **false negative is a liability**, not just a worse turn — so a deterministic guarantee is appropriate (and PRD-required: "Opt-out handling, DNC suppression, GDPR consent tracking").

**What deterministic matching must NOT do:** decide conversational intent, detect confirmations, or route turns. That is the LLM's job.

## Rationale

- **Correctness:** the model already handles language variance; tools enforce real-world truth. The brittle gate that caused the stalls disappears.
- **Free conversation + safe actions:** the LLM can answer questions, handle objections, and schedule in one natural flow, while tools guarantee no hallucinated bookings/emails (the original complaint).
- **Right tool for each job:** regex is excellent for *validation* and for *narrow, must-never-miss safety tripwires*; it is the wrong tool for *understanding*.
- **Industry alignment:** this is the standard agent pattern (and exactly what the LiveKit Agents 1.x framework is built around), so it composes with the planned LiveKit upgrade.

## Consequences

**Positive**
- Eliminates the phrasing-dependent booking handoff failures.
- One brain (the LLM) orchestrates; deterministic code is a thin, auditable trust/compliance boundary.
- Compliance guard becomes an explicit, testable layer (also satisfies a PRD requirement).

**Negative / costs**
- Requires tool-calling support in the OpenAI client and a tool-execution loop in the turn path.
- Tool calls add a round-trip on action turns (mitigated: most turns are pure conversation, no tool call).
- A real re-architecture of the booking module — must ship behind a feature flag with the existing path as fallback, and be validated on live calls before cutover.

**Migration**
- Build the new path behind `LLM_BOOKING_TOOLS_ENABLED` (default **off**). The existing regex/handler path stays the default until the tool path is validated on real calls, then becomes the default, then is removed. Detailed in the spec.

## Alternatives considered

1. **Patch the regex** (add "scheduling", "discovery call", treat dates as intent). Rejected as the primary fix: reduces but does not remove brittleness; still fights the model; still a binary handoff. (We did ship these as interim patches on `fix/` to keep the pilot working.)
2. **Let the LLM book freely, no handler.** Rejected: reintroduces hallucinated slots and false "booked/email sent" claims — the original production bug. The deterministic *action* boundary must stay.
3. **Keep the phase machine, make the LLM fill slots.** Rejected: still a rigid machine the model is bound to; the handoff desync remains.
