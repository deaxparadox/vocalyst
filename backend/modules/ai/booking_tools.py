"""Booking tools for the LLM (function calling) — see ADR 0001 / the spec.

The LLM converses freely and calls these tools when it needs real-world
availability or to book. The tools are the **deterministic trust boundary**:
they do the real Google Calendar / email work via the existing
:class:`CalendarService` + :class:`BookingMemory` and return **ground truth**
the model must speak from. The model can never invent a slot or claim a booking
the tools did not confirm:

* ``check_availability`` — real free slots for a date (with look-ahead).
* ``book_meeting`` — books ONLY a slot that was offered this call, is in the
  future (past the lead-time buffer), and has a valid lead email.
* ``end_call`` — signals the orchestrator to wrap up.

This module performs no NLU and no regex intent detection — that is the LLM's
job (ADR 0001). It only validates and executes.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo

from common.logging import get_logger
from config.settings import settings
from modules.ai.booking_handler import _is_past_slot, _parse_dt, _tz_or_utc
from modules.ai.booking_state import PHASE_BOOKED, BookingMemory, BookingState
from modules.calendar.exceptions import (
    CalendarAPIError,
    CalendarAuthError,
    NoCalendarError,
)
from modules.calendar.service import CalendarService

log = get_logger("ai.booking_tools")

# Inclusive start hour, exclusive end hour (in prospect's local time).
_PART_OF_DAY_HOURS: dict[str, tuple[int, int]] = {
    "morning": (0, 12),
    "afternoon": (12, 17),
    "evening": (17, 24),
}


def _filter_by_part_of_day(
    slots: list,
    part_of_day: str,
    tz_name: str,
) -> list:
    bounds = _PART_OF_DAY_HOURS.get(part_of_day)
    if not bounds or not tz_name:
        return slots
    start_h, end_h = bounds
    tz = ZoneInfo(tz_name)
    return [
        s for s in slots
        if start_h <= s.start.astimezone(tz).hour < end_h
    ]



def _is_valid_iana(tz: Optional[str]) -> bool:
    if not tz or not tz.strip():
        return False
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        ZoneInfo(tz.strip())
        return True
    except (ZoneInfoNotFoundError, ValueError):
        return False


def resolve_booking_timezone(
    *,
    lead_tz: Optional[str],
    campaign_tz: Optional[str],
    default_tz: str,
) -> tuple[str, bool]:
    """Resolve the timezone to book in, with NO silent UTC (spec §3.4, rule 5).

    Order: lead -> campaign -> business default. Returns ``(tz, used_default)``;
    ``used_default`` is True when neither lead nor campaign supplied a usable
    IANA zone, so the caller logs loudly and has the agent confirm the tz.
    """

    for candidate in (lead_tz, campaign_tz):
        if _is_valid_iana(candidate):
            return candidate.strip(), False
    return default_tz, True


# Spoken when the model can't conclude the booking within the round budget.
# Explicit, safe fallback (rule 5) — never a silent dead-end.
TOOL_LOOP_FALLBACK_REPLY = (
    "I want to make sure I get the details right — let me have the team follow up "
    "shortly to lock in a time that works for you."
)


async def run_booking_tool_loop(
    *,
    openai_client: Any,
    messages: list[dict[str, Any]],
    executor: Any,
    ctx: "BookingToolContext",
    tools: list[dict[str, Any]],
    max_rounds: int,
    call_id: str = "",
) -> tuple[str, Optional["ToolOutcome"], bool, Any]:
    """Drive the LLM tool-calling loop (spec §3.3).

    Each round: ask the model with tools; if it returns tool calls, execute each
    against the deterministic :class:`BookingToolExecutor` and append the
    ground-truth payload as a ``tool`` message, then loop. The loop ends when the
    model replies with plain text (no tool calls). Returns
    ``(reply_text, booked_outcome, end_call)``. ``booked_outcome`` is the
    ``ToolOutcome`` of a successful ``book_meeting`` (or None); the caller uses it
    to mark the meeting status. Rounds exhausted ⇒ explicit logged fallback.
    """

    cid = call_id or ctx.call_id
    booked_outcome: Optional[ToolOutcome] = None
    end_call = False
    last_stats: Any = None

    for _ in range(max(1, max_rounds)):
        result = await openai_client.complete_with_tools(messages, tools=tools, user=cid)
        last_stats = result.stats
        if not result.tool_calls:
            return result.text, booked_outcome, end_call, last_stats

        messages.append(result.assistant_message)
        for call in result.tool_calls:
            outcome = await executor.run(call.name, call.arguments, ctx)
            if outcome.end_call:
                end_call = True
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(outcome.payload),
                }
            )
            # On a confirmed booking, stop immediately and speak the ground-truth
            # confirmation. Continuing risks exhausting rounds (the user then hears
            # the generic fallback) or the model re-booking. Deterministic = safe.
            if outcome.meeting_booked:
                booked_outcome = outcome
                display = outcome.booked_start_display or "the time we discussed"
                confirm = f"You're all set — your meeting is booked for {display}."
                if outcome.payload.get("email_sent"):
                    confirm += " I've sent a calendar invite with the details to your email."
                return confirm, booked_outcome, end_call, last_stats

    log.warning("ai.booking_tool_loop.max_rounds_exhausted", call_id=cid)
    return TOOL_LOOP_FALLBACK_REPLY, booked_outcome, end_call, last_stats


# ---------------------------------------------------------------------------
# Tool schemas (OpenAI function-calling format)
# ---------------------------------------------------------------------------

BOOKING_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "check_availability",
            "description": (
                "Get real open meeting slots from the calendar. Call this before "
                "proposing or booking any time. Never state specific times that "
                "did not come from this tool."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "date": {
                        "type": "string",
                        "description": (
                            "Target date as YYYY-MM-DD in the prospect's local "
                            "timezone. Resolve relative dates (e.g. 'tomorrow', "
                            "'the 25th') yourself. Omit for the soonest availability."
                        ),
                    }
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_slot",
            "description": (
                "Check whether a specific time the prospect stated is available. "
                "Call this after the prospect gives a date and time. "
                "If available=true, call book_meeting immediately with the same start_iso. "
                "If available=false, tell the prospect and ask for a different time. "
                "Never state a time is available or unavailable without calling this first."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "start_iso": {
                        "type": "string",
                        "description": (
                            "The prospect's requested time as ISO 8601 with timezone offset "
                            "(e.g. '2026-07-01T15:00:00+05:30'). Resolve relative times "
                            "('Tuesday 3pm', 'tomorrow morning') yourself using TODAY's date "
                            "and the prospect's timezone before calling this."
                        ),
                    }
                },
                "required": ["start_iso"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "book_meeting",
            "description": (
                "Book a meeting at a slot that check_availability returned this "
                "call. Returns whether it actually booked and whether the "
                "confirmation email was sent — only claim success if the result "
                "says so."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "start_iso": {
                        "type": "string",
                        "description": "The start_iso of a slot returned by check_availability.",
                    }
                },
                "required": ["start_iso"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "end_call",
            "description": "End the call politely once business is done or the prospect wants to stop.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {"type": "string", "description": "Short reason."}
                },
                "required": [],
            },
        },
    },
]

TOOL_NAMES = {t["function"]["name"] for t in BOOKING_TOOLS}


# ---------------------------------------------------------------------------
# Execution context + result
# ---------------------------------------------------------------------------


@dataclass
class BookingToolContext:
    """Per-call inputs the executor needs (not exposed to the model)."""

    call_id: str
    org_id: Optional[uuid.UUID]
    lead_email: str = ""
    lead_name: str = ""
    timezone: str = "UTC"
    duration_minutes: int = 30


@dataclass
class ToolOutcome:
    """Executor result: the JSON payload for the model + side-effect flags."""

    payload: dict[str, Any]
    meeting_booked: bool = False
    booked_start_display: Optional[str] = None
    end_call: bool = False


# ---------------------------------------------------------------------------
# Executor
# ---------------------------------------------------------------------------


class BookingToolExecutor:
    """Runs the booking tools against the real calendar/email services."""

    def __init__(
        self, *, calendar_svc: CalendarService, booking_memory: BookingMemory
    ) -> None:
        self._cal = calendar_svc
        self._mem = booking_memory

    async def run(
        self, name: str, args: dict[str, Any], ctx: BookingToolContext
    ) -> ToolOutcome:
        try:
            if name == "check_availability":
                return await self._check_availability(args, ctx)
            if name == "check_slot":
                return await self._check_slot(args, ctx)
            if name == "book_meeting":
                return await self._book_meeting(args, ctx)
            if name == "end_call":
                return ToolOutcome(
                    payload={"ok": True}, end_call=True
                )
        except (NoCalendarError, CalendarAuthError, CalendarAPIError) as exc:
            log.warning(
                "booking_tools.calendar_unavailable",
                call_id=ctx.call_id,
                tool=name,
                error=str(exc),
            )
            return ToolOutcome(
                payload={
                    "error": "calendar_unavailable",
                    "message": "Calendar is unreachable; tell the prospect the team will follow up.",
                }
            )
        except Exception as exc:  # noqa: BLE001 — never crash the turn
            log.exception("booking_tools.tool_failed", call_id=ctx.call_id, tool=name)
            return ToolOutcome(
                payload={"error": "tool_failed", "message": str(exc)}
            )
        return ToolOutcome(payload={"error": f"unknown tool: {name}"})

    # ------------------------------------------------------------------

    async def _state(self, ctx: BookingToolContext) -> BookingState:
        state = await self._mem.get(ctx.call_id)
        state.call_id = ctx.call_id
        if ctx.org_id and not state.org_id:
            state.org_id = str(ctx.org_id)
        if ctx.lead_email and not state.lead_email:
            state.lead_email = ctx.lead_email
        if ctx.lead_name and not state.lead_name:
            state.lead_name = ctx.lead_name
        # Never silent UTC (rule 5): the caller resolves ctx.timezone explicitly;
        # the last resort is the configured business default, not UTC.
        state.timezone = ctx.timezone or state.timezone or settings.BUSINESS_DEFAULT_TIMEZONE
        state.duration_minutes = ctx.duration_minutes
        return state

    async def _check_availability(
        self, args: dict[str, Any], ctx: BookingToolContext
    ) -> ToolOutcome:
        tz = _tz_or_utc(ctx.timezone)
        part_of_day = (args.get("part_of_day") or "").strip().lower() or None
        # Fetch more slots when filtering by part_of_day so the 2-slot cap
        # is applied after filtering, not before.
        fetch_count = 8 if part_of_day else 2
        # Resolve the requested date (default: today in the lead's tz).
        target = self._resolve_date(args.get("date"), tz)
        slots = await self._cal.get_free_slots(
            org_id=ctx.org_id,
            target_date=target,
            duration_minutes=ctx.duration_minutes,
            timezone=ctx.timezone,
            count=fetch_count,
        )
        if part_of_day:
            slots = _filter_by_part_of_day(slots, part_of_day, ctx.timezone)
        # Look ahead when the target day has no (matching) slots.
        if not slots:
            for _ in range(max(0, settings.CALENDAR_SLOTS_LOOKAHEAD_DAYS)):
                target = target + timedelta(days=1)
                slots = await self._cal.get_free_slots(
                    org_id=ctx.org_id,
                    target_date=target,
                    duration_minutes=ctx.duration_minutes,
                    timezone=ctx.timezone,
                    count=fetch_count,
                )
                if part_of_day:
                    slots = _filter_by_part_of_day(slots, part_of_day, ctx.timezone)
                if slots:
                    break

        state = await self._state(ctx)
        offered = [
            {"start_iso": s.start.isoformat(), "display": s.start_display}
            for s in slots[:2]
        ]
        # Remember what we offered so book_meeting can refuse un-offered slots.
        state.suggested_slots = [s.model_dump(mode="json") for s in slots[:2]]
        await self._mem.save(ctx.call_id, state)
        log.info(
            "booking_tools.CHECK_AVAILABILITY",
            call_id=ctx.call_id,
            target_date=str(target),
            count=len(offered),
        )
        if not offered:
            return ToolOutcome(
                payload={"slots": [], "note": "No openings found in the next several days."}
            )
        return ToolOutcome(payload={"date": str(target), "slots": offered})

    async def _check_slot(
        self, args: dict[str, Any], ctx: BookingToolContext
    ) -> ToolOutcome:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        from modules.calendar.service import _format_display

        start_iso = str(args.get("start_iso") or "")
        start = _parse_dt(start_iso)
        if start is None:
            return ToolOutcome(
                payload={
                    "available": False,
                    "reason": "unparseable_time",
                    "message": "I didn't understand that time. Ask the prospect to repeat it.",
                }
            )

        # 1) Future + lead-time buffer.
        buffer_min = max(0, settings.CALENDAR_MIN_LEAD_MINUTES)
        if _is_past_slot(start) or start <= datetime.now(start.tzinfo) + timedelta(minutes=buffer_min):
            return ToolOutcome(
                payload={
                    "available": False,
                    "reason": "too_soon",
                    "message": "That time is too soon or has already passed. Ask for a future time.",
                }
            )

        # 2) Business hours: 09:00–18:00 in prospect's local timezone.
        try:
            tz = ZoneInfo(ctx.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            tz = ZoneInfo("UTC")
        local_dt = start.astimezone(tz)
        if not (9 <= local_dt.hour < 18):
            return ToolOutcome(
                payload={
                    "available": False,
                    "reason": "outside_business_hours",
                    "message": "That's outside business hours (9 AM – 6 PM). Ask for a time within that window.",
                }
            )

        # 3) Live availability check against Google Calendar.
        available = await self._cal.is_slot_available(
            org_id=ctx.org_id, start=start, duration_minutes=ctx.duration_minutes
        )
        if not available:
            return ToolOutcome(
                payload={
                    "available": False,
                    "reason": "slot_busy",
                    "message": "That time is already taken. Ask the prospect for a different time.",
                }
            )

        # 4) Authorize the slot into state so book_meeting's gate accepts it.
        display = _format_display(start, ctx.timezone)
        state = await self._state(ctx)
        state.suggested_slots = [{"start": start.isoformat(), "display": display}]
        await self._mem.save(ctx.call_id, state)

        log.info(
            "booking_tools.CHECK_SLOT_AVAILABLE",
            call_id=ctx.call_id,
            start_iso=start.isoformat(),
            display=display,
        )
        return ToolOutcome(
            payload={
                "available": True,
                "start_iso": start.isoformat(),
                "display": display,
            }
        )

    async def _book_meeting(
        self, args: dict[str, Any], ctx: BookingToolContext
    ) -> ToolOutcome:
        start_iso = str(args.get("start_iso") or "")
        state = await self._state(ctx)

        start = _parse_dt(start_iso)
        if start is None:
            return ToolOutcome(payload={"booked": False, "reason": "unparseable_time"})

        # 1) The slot must have been offered by check_availability this call.
        #    Compare parsed datetimes (robust to ISO formatting differences).
        offered = [
            d for d in (_parse_dt(str(s.get("start"))) for s in (state.suggested_slots or []))
            if d is not None
        ]
        if not any(abs((start - o).total_seconds()) < 60 for o in offered):
            log.info(
                "booking_tools.BOOK_REJECTED",
                call_id=ctx.call_id,
                reason="slot_not_offered",
                start_iso=start_iso,
            )
            return ToolOutcome(
                payload={
                    "booked": False,
                    "reason": "slot_not_offered",
                    "message": "Call check_availability first and book one of the returned slots.",
                }
            )

        # 2) Future + lead-time buffer.
        buffer_min = max(0, settings.CALENDAR_MIN_LEAD_MINUTES)
        if _is_past_slot(start) or start <= datetime.now(start.tzinfo) + timedelta(minutes=buffer_min):
            return ToolOutcome(
                payload={"booked": False, "reason": "slot_in_past_or_too_soon",
                         "message": "That slot is no longer bookable; offer a later one."}
            )

        # 3) Valid lead email (we never collect it on-call).
        from modules.ai.booking_handler import _is_valid_email

        if not state.lead_email or not _is_valid_email(state.lead_email):
            log.warning("booking_tools.BOOK_REJECTED", call_id=ctx.call_id, reason="no_email")
            return ToolOutcome(
                payload={"booked": False, "reason": "missing_email",
                         "message": "No email on file; tell the prospect the team will follow up to confirm."}
            )

        # 4) Re-check availability, then book.
        available = await self._cal.is_slot_available(
            org_id=ctx.org_id, start=start, duration_minutes=ctx.duration_minutes
        )
        if not available:
            return ToolOutcome(
                payload={"booked": False, "reason": "slot_taken",
                         "message": "That slot was just taken; call check_availability again."}
            )

        event = await self._cal.book_meeting(
            org_id=ctx.org_id,
            start=start,
            duration_minutes=ctx.duration_minutes,
            title="Meeting",
            description=f"Meeting booked via AI call with {state.lead_name}.",
            attendee_email=state.lead_email,
            attendee_name=state.lead_name,
            timezone=ctx.timezone,
        )

        email_sent = await self._send_confirmation(ctx, state, event)

        state.phase = PHASE_BOOKED
        state.booked_event_id = event.event_id
        state.meet_link = event.meet_link
        state.booked_start_display = event.start_display
        state.calendar_booked = True
        state.email_sent_success = email_sent
        await self._mem.save(ctx.call_id, state)

        log.info(
            "booking_tools.MEETING_BOOKED",
            call_id=ctx.call_id,
            start_display=event.start_display,
            email_sent=email_sent,
        )
        return ToolOutcome(
            payload={
                "booked": True,
                "display": event.start_display,
                "meet_link": event.meet_link,
                "email_sent": email_sent,
            },
            meeting_booked=True,
            booked_start_display=event.start_display,
        )

    async def _send_confirmation(
        self, ctx: BookingToolContext, state: BookingState, event
    ) -> bool:
        """Send the lead confirmation email (best-effort). Returns success."""

        from common.email.meeting_confirmation import send_meeting_confirmation
        from database.session import SessionLocal

        start = _parse_dt(event.start_iso) if getattr(event, "start_iso", None) else None
        try:
            db = SessionLocal()
            try:
                return bool(
                    await send_meeting_confirmation(
                        to_email=state.lead_email,
                        to_name=state.lead_name,
                        slot=start,
                        meet_link=event.meet_link or getattr(event, "html_link", None),
                        organizer_name="Our Team",
                        timezone=ctx.timezone,
                        duration_minutes=ctx.duration_minutes,
                        org_id=ctx.org_id,
                        db=db,
                    )
                )
            finally:
                db.close()
        except Exception as exc:  # noqa: BLE001 — email failure is non-fatal
            log.warning(
                "booking_tools.email_failed", call_id=ctx.call_id, error=str(exc)
            )
            return False

    @staticmethod
    def _resolve_date(raw: Optional[str], tz) -> date:
        if raw:
            try:
                return date.fromisoformat(raw[:10])
            except ValueError:
                pass
        return datetime.now(tz).date()
