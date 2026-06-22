"""Playbook conversation flow — stage tracking, question handling, call completion.

Tracks which playbook stages have completed so the agent never replays
identity checks or pitches.  Injects turn instructions for direct questions
and surfaces verified booking/email status to prevent hallucinations.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from modules.ai.schema import ChatMessage, MessageRole

# ---------------------------------------------------------------------------
# Playbook stages (outbound SDR default)
# ---------------------------------------------------------------------------

STAGE_IDENTITY = "identity"
STAGE_PITCH = "pitch"
STAGE_QUALIFY = "qualify"
STAGE_BOOK = "book"
STAGE_CLOSE = "close"

_DEFAULT_STAGE_ORDER = (
    STAGE_IDENTITY,
    STAGE_PITCH,
    STAGE_QUALIFY,
    STAGE_BOOK,
    STAGE_CLOSE,
)

_IDENTITY_ASK_PATTERNS = (
    r"\bis this\b",
    r"\bam i speaking with\b",
    r"\bmay i speak with\b",
    r"\bcan i speak (to|with)\b",
    r"\bhave i reached\b",
    r"\blooking for\b",
)

_IDENTITY_CONFIRM_PATTERNS = (
    r"\byes\b",
    r"\byeah\b",
    r"\byep\b",
    r"\bthis is\b",
    r"\bspeaking\b",
    r"\bthat'?s me\b",
    r"\bcorrect\b",
    r"\bright\b",
    r"\bhello\b",
    r"\bhi\b",
    r"\bhey\b",
    r"\bsure\b",
)

_IDENTITY_DENY_PATTERNS = (
    r"\bwrong (number|person)\b",
    r"\bnot (me|him|her|nishant)\b",
    r"\bno\b",
)

_PITCH_SIGNAL_PATTERNS = (
    r"\bcalling from\b",
    r"\breaching out\b",
    r"\breach out\b",
    r"\bwe (help|provide|offer)\b",
    r"\bour (platform|product|service|solution)\b",
    r"\bvalue prop",
    r"\bautomation\b",
    r"\bvoice agent",
)

_QUESTION_STARTERS = (
    "what ",
    "how ",
    "why ",
    "when ",
    "where ",
    "who ",
    "which ",
    "can you ",
    "could you ",
    "do you ",
    "does ",
    "is there ",
    "are you ",
    "will you ",
)

_CLOSING_ACK_PATTERNS = (
    r"\b(thanks|thank you|that'?s all|nothing else|no that'?s it)\b",
    r"\b(goodbye|bye|have a (good|great) (day|one))\b",
    r"\b(sounds good|perfect|great|awesome)\b",
    r"\b(okay|ok|alright)\b",
)

_EMAIL_REQUEST_PATTERNS = (
    r"\b(send|email).*(confirm|confirmation|invite|calendar)\b",
    r"\bconfirm.*(email|mail)\b",
    r"\bemail (me|it|that)\b",
)

# Unicode right single quotation mark (U+2019) — common in LLM output.
_UNICODE_APOSTROPHE = "\u2019"

_BOOKING_CLAIM_PATTERNS = (
    r"\bi(?:'ll| will) schedule\b",
    r"\bi(?:'ll| will) book\b",
    r"\bhas been (booked|scheduled)\b",
    r"\bi(?:'ve| have) (booked|scheduled)\b",
    r"\bmeeting is (set|confirmed|booked)\b",
    r"\bmeeting (is )?confirmed\b",
    r"\bmeeting (has been )?booked\b",
    r"\byou(?:'re| are) all set\b",
    r"\bcalendar invitation (has been )?sent\b",
    r"\bcalendar invite (has been )?sent\b",
    r"\bi(?:'ll| will) send (the |a )?(confirmation|invite|calendar)\b",
    r"\bi will send (the |a )?confirmation\b",
    r"\bconfirmation email (has been )?sent\b",
)

_EMAIL_CLAIM_PATTERNS = (
    r"\b(sent|sending).*(email|confirmation|invite)\b",
    r"\b(email|confirmation).*(sent|on its way)\b",
    r"\bi(?:'ll| will) send (the |a )?confirmation (email|invite)\b",
    r"\bi will send (the |a )?confirmation (email|invite)\b",
    r"\bemail (has been )?sent\b",
)

_MULTI_SLOT_OFFER_PATTERNS = (
    r"\bor\b.+\b(at|on)\b",  # "Tuesday at 10 or Thursday at 2"
    r"\b(first|second) (option|time|slot)\b",
)


@dataclass
class ConversationFlowState:
    """Per-call playbook progress persisted in Redis call meta."""

    completed_stages: list[str] = field(default_factory=list)
    identity_asked: bool = False
    pitch_delivered: bool = False
    call_complete_pending: bool = False
    call_complete: bool = False
    call_complete_reason: str | None = None

    def stage_done(self, stage: str) -> bool:
        return stage in self.completed_stages

    def mark_stage(self, stage: str) -> None:
        if stage not in self.completed_stages:
            self.completed_stages.append(stage)

    def to_dict(self) -> dict[str, Any]:
        return {
            "completed_stages": list(self.completed_stages),
            "identity_asked": self.identity_asked,
            "pitch_delivered": self.pitch_delivered,
            "call_complete_pending": self.call_complete_pending,
            "call_complete": self.call_complete,
            "call_complete_reason": self.call_complete_reason,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> ConversationFlowState:
        if not data:
            return cls()
        return cls(
            completed_stages=list(data.get("completed_stages") or []),
            identity_asked=bool(data.get("identity_asked")),
            pitch_delivered=bool(data.get("pitch_delivered")),
            call_complete_pending=bool(data.get("call_complete_pending")),
            call_complete=bool(data.get("call_complete")),
            call_complete_reason=data.get("call_complete_reason"),
        )


def _normalize_apostrophes(text: str) -> str:
    """Map Unicode apostrophes to ASCII so claim regexes match LLM output."""

    if not text:
        return text
    return text.replace(_UNICODE_APOSTROPHE, "'").replace("\u2018", "'")


def _matches_any(text: str, patterns: Iterable[str]) -> bool:
    lower = _normalize_apostrophes(text).lower()
    return any(re.search(p, lower) for p in patterns)


def is_direct_question(text: str) -> bool:
    """Return True when the user is asking for information."""

    t = (text or "").strip().lower()
    if not t:
        return False
    if t.endswith("?"):
        return True
    return any(t.startswith(s) for s in _QUESTION_STARTERS)


def is_email_request(text: str) -> bool:
    return _matches_any(text, _EMAIL_REQUEST_PATTERNS)


def is_closing_acknowledgment(text: str) -> bool:
    return _matches_any(text, _CLOSING_ACK_PATTERNS)


def agent_offered_multiple_slots(agent_text: str) -> bool:
    """Detect when the agent offered two or more specific time options."""

    if not agent_text:
        return False
    lower = agent_text.lower()
    if not _matches_any(lower, _MULTI_SLOT_OFFER_PATTERNS):
        return False
    # Require at least two time-like tokens (day name or clock time)
    time_tokens = re.findall(
        r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
        r"\d{1,2}\s*(?::\d{2})?\s*(?:am|pm))\b",
        lower,
    )
    return len(time_tokens) >= 2 or (
        " or " in lower and _matches_any(lower, (r"\bat\b", r"\bon\b"))
    )


def claims_booking_success(text: str) -> bool:
    return _matches_any(text or "", _BOOKING_CLAIM_PATTERNS)


def claims_email_sent(text: str) -> bool:
    return _matches_any(text or "", _EMAIL_CLAIM_PATTERNS)


def _assistant_texts(history: list[ChatMessage]) -> list[str]:
    return [
        m.content
        for m in history
        if m.role == MessageRole.ASSISTANT and (m.content or "").strip()
    ]


def _scan_identity_asked(history: list[ChatMessage]) -> bool:
    for text in _assistant_texts(history):
        if _matches_any(text, _IDENTITY_ASK_PATTERNS):
            return True
    return False


def _scan_pitch_delivered(history: list[ChatMessage], *, value_prop: str = "") -> bool:
    for text in _assistant_texts(history):
        if _matches_any(text, _PITCH_SIGNAL_PATTERNS):
            return True
        if value_prop and value_prop.lower()[:20] in text.lower():
            return True
    return False


def update_flow_from_turn(
    state: ConversationFlowState,
    *,
    user_text: str,
    history: list[ChatMessage],
    value_prop: str = "",
) -> ConversationFlowState:
    """Advance flow state based on the latest user turn and history."""

    if state.call_complete:
        return state

    if not state.identity_asked:
        state.identity_asked = _scan_identity_asked(history)

    user = (user_text or "").strip()
    if state.identity_asked and not state.stage_done(STAGE_IDENTITY) and user:
        if _matches_any(user, _IDENTITY_DENY_PATTERNS) and not _matches_any(
            user, _IDENTITY_CONFIRM_PATTERNS
        ):
            pass  # wrong person — let branches / GPT handle
        elif _matches_any(user, _IDENTITY_CONFIRM_PATTERNS):
            state.mark_stage(STAGE_IDENTITY)

    if not state.pitch_delivered:
        state.pitch_delivered = _scan_pitch_delivered(history, value_prop=value_prop)
        if state.pitch_delivered:
            state.mark_stage(STAGE_PITCH)

    # After identity + pitch, default stage is qualify
    if state.stage_done(STAGE_IDENTITY) and state.stage_done(STAGE_PITCH):
        if not state.stage_done(STAGE_QUALIFY):
            state.mark_stage(STAGE_QUALIFY)

    # Only end the call when the booking stage is confirmed AND the user
    # explicitly acknowledges a close phrase. Without the STAGE_BOOK guard
    # any "okay" / "great" after an unrelated booking-related phrase would
    # trigger call termination prematurely.
    if (
        state.call_complete_pending
        and state.stage_done(STAGE_BOOK)
        and is_closing_acknowledgment(user)
    ):
        state.call_complete = True
        state.call_complete_reason = "user_acknowledged_close"
        state.mark_stage(STAGE_CLOSE)

    return state


def mark_booking_complete(state: ConversationFlowState) -> ConversationFlowState:
    state.mark_stage(STAGE_BOOK)
    state.call_complete_pending = True
    return state


def flow_instruction_block(state: ConversationFlowState) -> str:
    """Turn-specific instructions injected into the system prompt."""

    lines = [
        "PLAYBOOK FLOW RULES (mandatory):",
        "- Never repeat a completed stage.",
        "- Ask at most one new playbook question per turn.",
    ]

    if state.identity_asked or state.stage_done(STAGE_IDENTITY):
        lines.append(
            "- Identity verification is DONE. Do NOT ask 'Is this …?' again."
        )
    elif not state.identity_asked:
        lines.append(
            "- First confirm you are speaking with the right person (once only)."
        )

    if state.stage_done(STAGE_PITCH):
        lines.append(
            "- The pitch was already delivered. Do NOT repeat the introduction "
            "or company pitch."
        )
    elif state.stage_done(STAGE_IDENTITY):
        lines.append(
            "- Deliver the one-sentence value pitch now (once only), then qualify."
        )

    if state.call_complete_pending:
        lines.append(
            "- The meeting is booked. Give a brief final confirmation. "
            "Do NOT restart qualification or repeat the pitch."
        )

    if state.call_complete:
        lines.append("- The call is ending. Say goodbye briefly.")

    return "\n".join(lines)


def question_instruction_block() -> str:
    return (
        "DIRECT QUESTION RULE (mandatory):\n"
        "The prospect asked a direct question. Answer it first in one or two "
        "short sentences using the company context and knowledge provided. "
        "Then continue the playbook with a single forward-moving question."
    )


def booking_truth_block(
    *,
    phase: str,
    calendar_booked: bool,
    email_sent: bool,
    booked_display: str | None = None,
) -> str:
    """Ground-truth booking status the model must not contradict."""

    lines = ["BOOKING STATUS (ground truth — do not contradict):"]

    if calendar_booked and booked_display:
        lines.append(f"- Meeting IS booked for: {booked_display}.")
    elif phase == "booked":
        lines.append("- Meeting IS booked.")
    elif phase in ("confirming", "suggesting", "asking_time", "asking_email"):
        lines.append(
            "- Booking is IN PROGRESS. Do NOT say the meeting is scheduled "
            "or that a calendar invite was sent."
        )
    else:
        lines.append(
            "- No meeting is booked yet. Do NOT claim a slot is confirmed "
            "or that you scheduled anything."
        )

    if email_sent:
        lines.append("- Confirmation email WAS sent successfully.")
    else:
        lines.append(
            "- Confirmation email has NOT been sent yet. Do NOT claim you "
            "sent or will send email unless the booking system confirms it."
        )

    lines.append(
        "- Do NOT state specific dates or times yourself — the scheduling system "
        "surfaces real availability. Offer to find a time and let it propose slots."
    )
    return "\n".join(lines)


def sanitize_hallucinated_claims(
    reply: str,
    *,
    calendar_booked: bool,
    email_sent: bool,
) -> str:
    """Strip false booking/email claims from a GPT reply."""

    if not reply:
        return reply

    normalized = _normalize_apostrophes(reply)

    needs_fix = False
    if not calendar_booked and claims_booking_success(normalized):
        needs_fix = True
    if not email_sent and claims_email_sent(normalized):
        needs_fix = True

    if not needs_fix:
        return reply

    # Replace with a safe clarification rather than a false confirmation
    if not calendar_booked:
        return (
            "Let me make sure we pick the right time. "
            "Which option works best for you?"
        )
    if not email_sent:
        return (
            "Your meeting is booked. I'm having a little trouble sending "
            "the confirmation email right now — our team will follow up shortly."
        )
    return reply


def goodbye_message(*, lead_name: str = "", booked_display: str | None = None) -> str:
    name = lead_name.strip() or "there"
    if booked_display:
        return (
            f"Perfect, {name}. You're all set for {booked_display}. "
            "Thanks for your time — have a great day. Goodbye!"
        )
    return (
        f"Thanks for your time, {name}. Have a great day. Goodbye!"
    )
