"""Phase 3 — booking-enabled LiveKit Agents worker (ADR 0002 / spec §4.3).

Adds scheduling to the validated Phase-2 voice pipeline by exposing the EXISTING,
live-validated booking logic as framework @function_tools:
  * check_availability / book_meeting / end_call  ->  modules.ai.booking_tools.BookingToolExecutor

The booking/calendar/validation logic is REUSED, not rewritten. The agent's LLM
(livekit-plugins-openai) drives the tools; the executor stays the deterministic
trust boundary (offered-slot/future/lead-time/valid-email checks, real calendar).

Run (agent venv), with a test org that has a connected Google Calendar + a lead
email so book_meeting can complete:

  TEST_BOOKING_ORG_ID=<org-uuid> TEST_LEAD_EMAIL=<email> TEST_LEAD_NAME="Test Lead" \
    venv/alex-agent/bin/python backend/agent_service/booking_worker.py console
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

# Make the backend package root importable (config.*, modules.*) regardless of how
# the worker is launched (script dir is agent_service/, not backend/).
_BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

# Load backend/.env into os.environ BEFORE importing config/modules — the backend
# modules build `settings` at import time and need the env present.
_BACKEND_ENV = _BACKEND_ROOT / ".env"
load_dotenv(_BACKEND_ENV)

from livekit.agents import (  # noqa: E402
    Agent,
    AgentSession,
    JobContext,
    RunContext,
    StopResponse,
    TurnHandlingOptions,
    WorkerOptions,
    cli,
    function_tool,
    inference,
)
from livekit.agents.voice.room_io import AudioInputOptions, RoomOptions  # noqa: E402
from livekit.agents.metrics import LLMMetrics  # noqa: E402
from livekit.agents.worker import ServerEnvOption
from livekit.plugins import deepgram, elevenlabs, openai  # noqa: E402

# Backend shared modules (openai-free) — safe now that env is loaded.
# Import the full model registry so SQLAlchemy can resolve cross-table foreign
# keys (e.g. calendar_integrations.organization_id -> organizations.id) when it
# flushes — the backend does this at startup; the agent must too.
import database.models  # noqa: E402,F401
from common.logging import get_logger  # noqa: E402
from config.settings import settings  # noqa: E402
from modules.ai.booking_state import BookingMemory  # noqa: E402
from modules.ai.booking_tools import (  # noqa: E402
    BookingToolContext,
    BookingToolExecutor,
    resolve_booking_timezone,
)
from modules.ai.compliance import detect_compliance_event  # noqa: E402
from modules.ai.memory import ConversationMemory  # noqa: E402
from modules.ai.openai_client import OpenAIClient  # noqa: E402
from modules.ai.prompts import render_system_prompt  # noqa: E402
from modules.ai.schema import ChatTurnStats  # noqa: E402
from modules.ai.service import AIService  # noqa: E402
from modules.calendar.service import CalendarService  # noqa: E402
from modules.playbook.runtime import PlaybookRuntimeConfig  # noqa: E402

log = get_logger("agent.booking")

_OPT_OUT_REPLY = (
    "Understood — I'll take you off our list and you won't get further calls. "
    "Sorry for the interruption, and have a good day."
)

# --- Provider + sensitivity config (shared with the Phase-2 spike) ---------
USE_MODEL_TURN_DETECTOR = True
VAD_ACTIVATION_THRESHOLD = 0.3
VAD_MIN_SPEECH_DURATION = 0.05
INTERRUPTION_MIN_DURATION = 0.3
INTERRUPTION_MIN_WORDS = 0
ELEVEN_VOICE_ID = "exsUS4vynmxd379XN4yO"
ELEVEN_MODEL = "eleven_turbo_v2_5"
DEEPGRAM_MODEL = "nova-3"
OPENAI_MODEL = "gpt-4o"


def _require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} is required — set it in {_BACKEND_ENV}")
    return value


@dataclass
class BookingUserData:
    """Per-call booking context + executor + persistence, on the AgentSession."""

    executor: BookingToolExecutor
    ctx: BookingToolContext
    ai_service: AIService
    memory: ConversationMemory
    call_id: str
    organization_id: uuid.UUID


# --- Tools: thin wrappers over the validated executor (ground truth) --------
@function_tool
async def check_availability(
    ctx: RunContext, date: str | None = None, part_of_day: str | None = None
) -> dict:
    """Get real open meeting slots from the calendar. Call this BEFORE proposing
    or booking any time. `date` is YYYY-MM-DD (or omit for the soonest). Never
    state times that did not come from this tool."""
    ud: BookingUserData = ctx.userdata
    outcome = await ud.executor.run(
        "check_availability", {"date": date, "part_of_day": part_of_day}, ud.ctx
    )
    return outcome.payload


@function_tool
async def check_slot(ctx: RunContext, start_iso: str) -> dict:
    """Check whether a specific time the prospect stated is available. Call this
    after the prospect names a date and time. If available=true, call book_meeting
    immediately with the same start_iso. Never state availability without calling this."""
    ud: BookingUserData = ctx.userdata
    outcome = await ud.executor.run(
        "check_slot", {"start_iso": start_iso}, ud.ctx
    )
    return outcome.payload


@function_tool
async def book_meeting(ctx: RunContext, start_iso: str) -> dict:
    """Book a meeting. `start_iso` MUST be the exact `start_iso` string that
    check_availability returned, verbatim. Returns whether it was booked; relay
    only what this returns — never claim a booking it did not confirm."""
    ud: BookingUserData = ctx.userdata
    outcome = await ud.executor.run("book_meeting", {"start_iso": start_iso}, ud.ctx)
    if outcome.meeting_booked:
        # Record on the call so dashboards/summaries show it (read by finalize_call).
        try:
            await ud.memory.set_meta(ud.call_id, {"meeting_status": "booked"})
            await ud.ai_service.mark_call_booking_complete(ud.call_id)
        except Exception:  # noqa: BLE001 — never fail the booking on a status write
            log.exception("agent.meeting_status_persist_failed", call_id=ud.call_id)
    return outcome.payload


@function_tool
async def end_call(ctx: RunContext, reason: str = "") -> dict:
    """End the call politely once scheduling is done or the prospect opts out."""
    async def _close_after_goodbye() -> None:
        # Give the LLM's goodbye utterance time to be synthesised and played
        # before tearing down the session (~4 s covers TTS + playout for a
        # short closing sentence).
        await asyncio.sleep(4)
        try:
            await ctx.session.aclose()
        except Exception:  # noqa: BLE001
            pass
    asyncio.create_task(_close_after_goodbye())
    return {"ok": True}


class BookingAgent(Agent):
    """Agent with the booking tools + a deterministic compliance tripwire."""

    def __init__(self, instructions: str) -> None:
        super().__init__(
            instructions=instructions,
            tools=[check_availability, check_slot, book_meeting, end_call],
        )

    async def on_user_turn_completed(self, turn_ctx, new_message) -> None:
        # Deterministic opt-out/DNC tripwire BEFORE the LLM responds (ADR 0001).
        text = (new_message.text_content or "")
        event = detect_compliance_event(text)
        if event is not None and event.kind == "opt_out":
            log.info("agent.compliance.opt_out", text=text[:120])
            # TODO(Phase 3 tail): also record campaign outcome "opted_out" (DNC) so
            # the dialer suppresses future calls — no lead-level suppress API today.
            speech = self.session.say(_OPT_OUT_REPLY, allow_interruptions=False)
            try:
                await speech.wait_for_playout()
            except Exception:  # noqa: BLE001 — never block the hang-up on playout
                pass
            await self.session.aclose()
            raise StopResponse()  # cancel the normal LLM reply for this turn
        if event is not None:
            # abuse / injection: log; the system prompt already instructs the agent
            # to de-escalate / stay in role (defense-in-depth).
            log.info("agent.compliance.flagged", kind=event.kind, text=text[:120])


def _booking_tools_block(*, tz: str, today, confirm_tz: bool) -> str:
    """Scheduling guidance layered on top of the playbook's own system prompt."""
    lines = [
        f"TODAY is {today.isoformat()} ({today.strftime('%A')}) in {tz}. Resolve relative "
        "dates (today, tomorrow, 'the 25th') from this date; NEVER use a past year.",
        "To schedule a meeting: ask the prospect when they are available. When they name a date "
        "and time, call check_slot with that time. If check_slot returns available=true, call "
        "book_meeting immediately with the same start_iso. If check_slot returns available=false, "
        "tell the prospect that time is taken and ask for a different one. "
        "Only call check_availability if the prospect explicitly asks what times are open — "
        "it is a fallback, not the default opening move. "
        "State only availability/booking facts a tool returned; never invent times "
        "or claim a booking/email a tool did not confirm.",
        "Once book_meeting returns booked=true, confirm the meeting time and tell the "
        "prospect a calendar invite is on its way, then call end_call.",
        f"Express times in the prospect's timezone ({tz}). When saying a time, use the exact display string from the slot (e.g. '9:30 AM' or '10 AM') — never say 'o'clock'.",
        "Interpret casual affirmatives ('yeah', 'yep', 'sure', 'okay', 'go ahead') as YES and "
        "casual negatives ('nope', 'nah') as NO — do not ask the prospect to clarify an obvious answer.",
    ]
    if confirm_tz:
        lines.append(
            f"No timezone was provided, so you are assuming {tz} — confirm it verbally before booking."
        )
    return " ".join(lines)


def _fallback_instructions(*, tz: str, today, confirm_tz: bool) -> str:
    """Used only when no playbook is attached to the call."""
    return (
        "You are Sarah, a friendly, concise SDR for Aifficient. Speak naturally and briefly, "
        "like a real phone call; let the caller interrupt you. No emojis or symbols. "
        + _booking_tools_block(tz=tz, today=today, confirm_tz=confirm_tz)
    )


def _build_userdata(ctx: JobContext) -> tuple[BookingUserData, str, object, bool, dict]:
    """Resolve booking context from job metadata (real call) or TEST_* env (console)."""
    meta: dict = {}
    raw = getattr(ctx.job, "metadata", None) if ctx.job else None
    if raw:
        try:
            meta = json.loads(raw)
        except (ValueError, TypeError):
            meta = {}

    org_id = meta.get("org_id") or os.environ.get("TEST_BOOKING_ORG_ID")
    if not org_id:
        raise RuntimeError(
            "No org_id in job metadata and TEST_BOOKING_ORG_ID unset — required to reach the calendar."
        )
    lead_email = meta.get("lead_email") or os.environ.get("TEST_LEAD_EMAIL", "")
    lead_name = meta.get("lead_name") or os.environ.get("TEST_LEAD_NAME", "")

    tz, used_default = resolve_booking_timezone(
        lead_tz=meta.get("timezone"),
        campaign_tz=meta.get("campaign_timezone"),
        default_tz=settings.BUSINESS_DEFAULT_TIMEZONE,
    )
    org_uuid = uuid.UUID(str(org_id))
    call_id = ctx.room.name
    booking_ctx = BookingToolContext(
        call_id=call_id,
        org_id=org_uuid,
        lead_email=lead_email,
        lead_name=lead_name,
        timezone=tz,
        duration_minutes=settings.CALENDAR_DEFAULT_DURATION_MINUTES,
    )
    executor = BookingToolExecutor(
        calendar_svc=CalendarService(), booking_memory=BookingMemory()
    )
    memory = ConversationMemory()
    ai_service = AIService(openai=OpenAIClient(), memory=memory)
    userdata = BookingUserData(
        executor=executor,
        ctx=booking_ctx,
        ai_service=ai_service,
        memory=memory,
        call_id=call_id,
        organization_id=org_uuid,
    )
    today_local = datetime.now(ZoneInfo(tz)).date()
    return userdata, tz, today_local, used_default, meta


async def entrypoint(ctx: JobContext) -> None:
    await ctx.connect()
    userdata, tz, today_local, used_default, meta = _build_userdata(ctx)

    # Bridge to the dashboards: create the AICall row this call writes to (the
    # embedded path does this in AIService.start_call; the worker must too).
    # TEST_PLAYBOOK_ID lets `console` mode simulate a dispatched playbook locally.
    playbook_id = meta.get("playbook_id") or os.environ.get("TEST_PLAYBOOK_ID")
    campaign_id = meta.get("campaign_id")
    try:
        await userdata.ai_service.start_call(
            call_id=userdata.call_id,
            persona=meta.get("persona"),
            framework=meta.get("framework"),
            playbook_id=uuid.UUID(playbook_id) if playbook_id else None,
            campaign_id=uuid.UUID(campaign_id) if campaign_id else None,
            organization_id=userdata.organization_id,
            extra_context=meta,
        )
    except Exception:  # noqa: BLE001 — don't abort the call if the row write fails
        log.exception("agent.start_call_failed", call_id=userdata.call_id)

    # Persist each user/assistant turn (paired) to memory + transcript rows so the
    # call transcript + summary appear in the dashboards.
    _pending_user = {"text": ""}
    _pending_llm: dict = {"m": None}  # latest LLMMetrics for the current turn

    def _on_metrics(ev) -> None:
        if isinstance(ev.metrics, LLMMetrics):
            _pending_llm["m"] = ev.metrics

    def _on_item(ev) -> None:
        item = ev.item
        text = (getattr(item, "text_content", None) or "")
        role = getattr(item, "role", None)
        if role == "user":
            _pending_user["text"] = text
        elif role == "assistant" and text:
            user_text = _pending_user["text"]
            _pending_user["text"] = ""
            lm = _pending_llm["m"]
            _pending_llm["m"] = None
            if lm is not None:
                stats = ChatTurnStats(
                    latency_ms=int(lm.duration * 1000),
                    ttft_ms=int(lm.ttft * 1000),
                    prompt_tokens=lm.prompt_tokens,
                    completion_tokens=lm.completion_tokens,
                    total_tokens=lm.total_tokens,
                    model=(lm.metadata.model_name or "") if lm.metadata else "",
                )
            else:
                stats = ChatTurnStats()
            asyncio.create_task(
                userdata.ai_service.record_handler_turn(
                    call_id=userdata.call_id,
                    user_text=user_text,
                    assistant_text=text,
                    organization_id=userdata.organization_id,
                    source="agent",
                    stats=stats,
                )
            )

    async def _finalize() -> None:
        try:
            await userdata.ai_service.finalize_call(
                call_id=userdata.call_id,
                organization_id=userdata.organization_id,
                summarise=True,
                clear_memory=False,
            )
        except Exception:  # noqa: BLE001
            log.exception("agent.finalize_failed", call_id=userdata.call_id)

    ctx.add_shutdown_callback(_finalize)

    # Apply the DISPATCHED playbook (persona/script/voice/opening). start_call wrote
    # the resolved runtime to Redis meta; reconstruct it here. This is what makes the
    # agent use the campaign's playbook instead of a generic default.
    runtime: PlaybookRuntimeConfig | None = None
    try:
        meta_after = await userdata.memory.get_meta(userdata.call_id)
        runtime = PlaybookRuntimeConfig.from_meta(meta_after or {})
    except Exception:  # noqa: BLE001
        log.exception("agent.playbook_load_failed", call_id=userdata.call_id)

    booking_block = _booking_tools_block(tz=tz, today=today_local, confirm_tz=used_default)
    if runtime is not None:
        instructions = render_system_prompt(
            playbook=runtime,
            extra_context={
                "lead_name": userdata.ctx.lead_name or "there",
                "workflow_block": booking_block,
            },
            language=meta.get("language", "en"),
        )
        # `meta["voice_id"]` is the RUNTIME-EFFECTIVE voice resolved in
        # initiate_outbound (campaign override -> playbook default ->
        # country-based -> env fallback) — it must win over `runtime.voice_id`,
        # which is only ever the playbook's OWN default, reconstructed here
        # from the Redis snapshot. Falling back to `runtime.voice_id` keeps
        # console/test dispatches (no telephony `meta`) working unchanged.
        resolved_voice_id = meta.get("voice_id") or runtime.voice_id
        resolved_voice_provider = (
            meta.get("voice_provider") or runtime.voice_provider or "elevenlabs"
        )
        voice_id = (
            resolved_voice_id
            if resolved_voice_provider == "elevenlabs" and resolved_voice_id
            else ELEVEN_VOICE_ID
        )
        opening_line = meta.get("opening_line") or runtime.opening_line
        log.info(
            "agent.playbook_applied",
            call_id=userdata.call_id,
            persona=runtime.persona_name,
            voice_id=voice_id,
            has_opening=bool(opening_line),
        )
    else:
        instructions = _fallback_instructions(tz=tz, today=today_local, confirm_tz=used_default)
        voice_id = (
            meta.get("voice_id")
            if (meta.get("voice_provider") or "elevenlabs") == "elevenlabs" and meta.get("voice_id")
            else ELEVEN_VOICE_ID
        )
        opening_line = None
        log.warning("agent.no_playbook_using_fallback", call_id=userdata.call_id)

    turn_handling: TurnHandlingOptions = {
        "interruption": {
            "min_duration": INTERRUPTION_MIN_DURATION,
            "min_words": INTERRUPTION_MIN_WORDS,
        },
    }
    if USE_MODEL_TURN_DETECTOR:
        turn_handling["turn_detection"] = inference.TurnDetector()

    session = AgentSession(
        userdata=userdata,
        vad=inference.VAD(
            model="silero",
            activation_threshold=VAD_ACTIVATION_THRESHOLD,
            min_speech_duration=VAD_MIN_SPEECH_DURATION,
        ),
        stt=deepgram.STT(
            model=DEEPGRAM_MODEL,
            language=meta.get("language", "en"),
            api_key=_require("DEEPGRAM_API_KEY"),
        ),
        llm=openai.LLM(model=OPENAI_MODEL, api_key=_require("OPENAI_API_KEY")),
        tts=elevenlabs.TTS(
            voice_id=voice_id, model=ELEVEN_MODEL, api_key=_require("ELEVENLABS_API_KEY")
        ),
        turn_handling=turn_handling,
    )
    session.on("metrics_collected", _on_metrics)
    session.on("conversation_item_added", _on_item)

    agent = BookingAgent(instructions=instructions)

    await session.start(
        agent=agent,
        room=ctx.room,
        room_options=RoomOptions(audio_input=AudioInputOptions()),
    )
    # Let the SIP audio path settle so the opening isn't clipped mid-sentence
    # (configurable via PHONE_OPENING_DELAY_SECONDS).
    await asyncio.sleep(settings.PHONE_OPENING_DELAY_SECONDS)
    if opening_line:
        # Speak the playbook's configured opening line verbatim.
        session.say(opening_line)
    else:
        # Fire-and-forget: the session handles reply generation internally.
        # Do NOT await — awaiting blocks the entrypoint for the full
        # LLM+TTS+playout duration, which mutes STT input long enough to
        # trigger Deepgram's 30-second inactivity timeout and crash the session.
        session.generate_reply(
            instructions="Greet the caller warmly and offer to set up a quick discovery call."
        )


if __name__ == "__main__":
    # agent_name => EXPLICIT dispatch: this worker ONLY joins rooms dispatched to
    # "aifficient-booking" (or picked by name in the Playground). It will NOT auto-join
    # production call rooms, so it runs safely alongside the existing embedded agent.
    # num_idle_processes keeps a warmed job process ready so the first turns aren't
    # slowed by a cold process spawn ("no warmed process available for job").
    
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            agent_name="aifficient-booking",
            num_idle_processes=ServerEnvOption(
                dev_default=0, prod_default=settings.LIVEKIT_PROD_DEFAULT_PROCESSES
            )
        )
    )
