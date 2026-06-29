    # Spec: `check_slot` — Prospect-Led Booking Flow

**Date:** 2026-06-29  
**Branch:** `feat/livekit-agents-upgrade`  
**Status:** Approved — ready to implement

---

## Problem

The agent currently drives the scheduling conversation: it calls `check_availability`, gets a list of free slots, presents them to the prospect, and waits for the prospect to pick one. This creates two problems:

1. **Slot count is a perpetual tuning problem.** Offer too few (current: 2) and the prospect has no choices. Offer too many and the call feels like reading out a menu.
2. **Unnatural flow.** Real schedulers don't read out time slots — they ask "when works for you?" and then check that time.

The fix is to invert the flow: the prospect states their preferred time, the agent checks it, and books if free. `check_availability` becomes a fallback for when the prospect has no preference.

---

## Verified Facts (from code audit, 2026-06-29)

- `book_meeting` has a hard gate at `booking_tools.py:390–409` (`slot_not_offered`) — it only books a `start_iso` that exists in `state.suggested_slots`. Only `_check_availability` currently writes to that field. No other path exists.
- `is_slot_available()` (`calendar/service.py:509–631`) is production-ready: full Google FreeBusy call, auth-refresh, logging. It does **not** enforce business hours (09:00–18:00). Currently only used internally in `book_meeting` as the live re-check before committing.
- `check_slot` does not exist anywhere in the codebase. Confirmed with grep.
- `BookingState.suggested_slots` (`booking_state.py:78`) is a plain `list[dict]`. Any tool that writes a compatible dict to it will satisfy the `book_meeting` gate — no schema change needed.
- Business hours (09:00–18:00 in prospect's local timezone) are enforced only in `_fetch_free_slots_sync` (`calendar/service.py:362–368`). `is_slot_available` does not enforce them. `check_slot` must add its own business-hours check.
- The system prompt exists in **two places**: `booking_worker.py:_booking_tools_block` (LiveKit agent path) and `service.py:_booking_tools_instruction` (embedded path). Both currently say "call check_availability first." Both must be updated.

---

## Solution

Add a new tool `check_slot` that:
1. Validates the prospect-stated time (parseable, future, within business hours)
2. Calls `is_slot_available()` against Google Calendar
3. On success: writes the slot to `state.suggested_slots` so `book_meeting`'s existing gate accepts it
4. On failure: returns a structured error telling the LLM what went wrong

`book_meeting` is **not changed**. The `slot_not_offered` gate stays intact — it is the trust boundary. `check_slot` simply becomes a second way to authorize a slot into `suggested_slots`.

---

## New Tool: `check_slot`

### Tool Schema (OpenAI function-calling format)

```python
{
    "type": "function",
    "function": {
        "name": "check_slot",
        "description": (
            "Check whether a specific time the prospect stated is available. "
            "Call this after the prospect gives a date and time. "
            "If available, call book_meeting immediately with the same start_iso. "
            "If not, tell the prospect and ask for a different time. "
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
}
```

### Validation Sequence (fail-fast, in order)

| Step | Check | `reason` on failure | `message` to LLM |
|------|--------|---------------------|------------------|
| 1 | `start_iso` is a parseable datetime | `unparseable_time` | `"I didn't understand that time. Ask the prospect to repeat it."` |
| 2 | Slot is in the future AND past lead-time buffer (`CALENDAR_MIN_LEAD_MINUTES`) | `too_soon` | `"That time is too soon or has already passed. Ask for a future time."` |
| 3 | Slot falls within 09:00–18:00 in prospect's local timezone | `outside_business_hours` | `"That's outside business hours (9 AM – 6 PM). Ask for a time within that window."` |
| 4 | `is_slot_available(org_id, start, duration_minutes)` returns True | `slot_busy` | `"That time is already taken. Ask the prospect for a different time."` |
| 5 | Write slot to `state.suggested_slots`, return success | — | — |

### Success Response

```json
{
  "available": true,
  "start_iso": "2026-07-01T15:00:00+05:30",
  "display": "3 PM, July 1"
}
```

### Failure Response

```json
{
  "available": false,
  "reason": "slot_busy",
  "message": "That time is already taken. Ask the prospect for a different time."
}
```

### `suggested_slots` Write Format

On success, the slot must be written to `state.suggested_slots` in the same format `_check_availability` uses, so `book_meeting`'s gate accepts it without modification:

```python
state.suggested_slots = [{"start": start.isoformat(), "display": display_str}]
```

---

## Changes to `book_meeting`

**None.** Zero changes to `_book_meeting`, its validation sequence, or the `slot_not_offered` gate. The gate already works — `check_slot` feeds into the same `state.suggested_slots` field that satisfies it.

---

## Changes to `check_availability`

**None.** It remains fully functional. Its role changes from "default opening move" to "fallback when the prospect asks what times are open." The tool itself is untouched.

---

## System Prompt Changes

Both locations must be updated to the same intent.

### `booking_worker.py` — `_booking_tools_block()`

**Remove:**
```
To schedule: call check_availability, then book_meeting with the EXACT start_iso it returned.
```

**Replace with:**
```
To schedule a meeting: ask the prospect when they are available. When they name a date and time,
call check_slot with that time. If check_slot returns available=true, call book_meeting immediately
with the same start_iso. If check_slot returns available=false, tell the prospect that time is taken
and ask for a different one. Only call check_availability if the prospect explicitly asks what times
are open — it is a fallback, not the default opening move.
```

### `service.py` — `_booking_tools_instruction()`

Same replacement as above.

---

## Files to Change

| File | What changes |
|------|-------------|
| `backend/modules/ai/booking_tools.py` | Add `check_slot` to `BOOKING_TOOLS` list; add `_check_slot()` method to `BookingToolExecutor`; add `"check_slot"` dispatch in `run()` |
| `backend/agent_service/booking_worker.py` | Add `@function_tool check_slot()` wrapper; add to `BookingAgent.tools`; update `_booking_tools_block` system prompt |
| `backend/modules/ai/service.py` | Update `_booking_tools_instruction` system prompt |
| `backend/tests/unit/test_booking_tools_unit.py` | Update `test_tool_schemas_are_well_formed`; add `check_slot` test cases (see below) |

---

## Tests to Add (in `test_booking_tools_unit.py`)

| Test name | What it asserts |
|-----------|-----------------|
| `test_check_slot_available_stores_in_suggested_slots` | On `is_slot_available=True`, `state.suggested_slots` contains the slot in the format `book_meeting` expects |
| `test_check_slot_then_book_succeeds` | Full path — `check_slot` → `book_meeting` — with no `check_availability` call at any point |
| `test_check_slot_busy_returns_false` | `is_slot_available=False` → `available: false`, `reason: slot_busy`, slot NOT written to `suggested_slots` |
| `test_check_slot_rejects_past_time` | Time in the past → `available: false`, `reason: too_soon` |
| `test_check_slot_rejects_too_soon` | Time within lead buffer → `available: false`, `reason: too_soon` |
| `test_check_slot_rejects_outside_business_hours` | 07:00 or 20:00 in prospect's timezone → `available: false`, `reason: outside_business_hours` |
| `test_check_slot_unparseable` | Garbage `start_iso` string → `available: false`, `reason: unparseable_time` |
| `test_check_slot_calendar_error_degrades_gracefully` | `CalendarAPIError` raised → `error: calendar_unavailable` — consistent with existing tool error handling pattern |

### Update existing test

`test_tool_schemas_are_well_formed` currently asserts:
```python
assert names == {"check_availability", "book_meeting", "end_call"}
```
Update to:
```python
assert names == {"check_availability", "check_slot", "book_meeting", "end_call"}
```

---

## What Is NOT Changing

- `book_meeting` — zero changes to code or behavior
- `check_availability` — zero changes; still works as a fallback
- `BookingState` schema — `suggested_slots` field already exists, format already compatible
- `is_slot_available()` in `CalendarService` — used as-is, no changes
- The `slot_not_offered` gate — stays intact; remains the trust boundary
- Redis slot cache — untouched (the separate `count`-not-in-cache-key bug is a different fix)
- All existing tests — none deleted or broken; `test_book_meeting_rejects_unoffered_slot` stays valid because `check_slot` authorizes via the same `suggested_slots` mechanism

---

## Conversation Flow Comparison

### Before (agent-led)
```
Agent  → calls check_availability → gets ["9 AM", "10 AM"]
Agent  → "I have 9 AM or 10 AM on Tuesday — which works?"
Person → "10 AM"
Agent  → calls book_meeting("...T10:00...")
```

### After (prospect-led)
```
Agent  → "When works best for you?"
Person → "Tuesday at 3 PM"
Agent  → calls check_slot("...T15:00...")  → available: true
Agent  → calls book_meeting("...T15:00...")
```

### Fallback (when prospect has no preference)
```
Agent  → "When works best for you?"
Person → "I don't know, what do you have?"
Agent  → calls check_availability() → gets ["9 AM", "10 AM"]
Agent  → "I have 9 AM or 10 AM — which works?"
```
