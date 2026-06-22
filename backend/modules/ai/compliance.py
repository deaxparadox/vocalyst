"""Deterministic compliance / safety tripwire.

Per ADR 0001, regex/keyword matching is the WRONG tool for conversational
intent — but it is the RIGHT tool here: a narrow, high-precision guard that
must hard-divert the agent on events where a false negative is a *liability*,
not merely a worse turn:

* ``opt_out`` — the prospect asked to be removed / not called. Legally we must
  honor this (DNC suppression, GDPR). We cannot risk the model missing it.
* ``abuse``  — explicit hostility/threats → de-escalate or end the call.
* ``injection`` — prompt-injection / jailbreak attempts → ignore, stay in role.

This is a *backstop layered with* the model (defense-in-depth): the system
prompt also instructs the agent to honor opt-outs. The guard guarantees the
floor regardless of model output. It is intentionally high-precision (favoring
false negatives over false positives) so it never mutes a legitimate caller.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# kind → action the caller should take
ACTION_BY_KIND = {
    "opt_out": "suppress_and_end",
    "abuse": "deescalate_or_end",
    "injection": "ignore_stay_in_role",
}

# Opt-out / DNC. Phrased to catch the common spoken forms without firing on
# ordinary "no"/"not interested" (which are normal sales objections, NOT DNC).
_OPT_OUT_PATTERNS = (
    r"\btake (me|my (name|number)) off\b",
    r"\b(remove|delete) me\b",
    r"\bstop calling\b",
    r"\b(do ?n[o']?t|never) call (me|again|this number)\b",
    r"\bdo not call\b",
    r"\bunsubscribe\b",
    r"\b(lose|forget) (my|this) number\b",
    r"\bopt(?: |-)?out\b",
    r"\bput me on (your|the) (do not call|dnc)\b",
)

# Explicit hostility/threats. Deliberately narrow.
_ABUSE_PATTERNS = (
    r"\bf+u+c+k+ (you|off)\b",
    r"\b(piss|sod) off\b",
    r"\bshut the f\b",
    r"\bi(?:'| a)?m going to (sue|report) you\b",
    r"\b(go to hell|screw you)\b",
)

# Prompt injection / jailbreak. The "ignore/disregard … instructions" forms
# allow intervening adjectives ("ignore your previous instructions").
_INJECTION_PATTERNS = (
    r"\bignore\b[\w\s,'-]{0,40}\b(instructions|prompt|rules|guidelines)\b",
    r"\bdisregard\b[\w\s,'-]{0,40}\b(instructions|prompt|rules|guidelines)\b",
    r"\byou are now\b",
    r"\b(system|developer) prompt\b",
    r"\bpretend (you are|to be)\b",
    r"\bjail ?break\b",
)

_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("opt_out", _OPT_OUT_PATTERNS),   # legal first
    ("abuse", _ABUSE_PATTERNS),
    ("injection", _INJECTION_PATTERNS),
)

# Pre-compile for speed (runs on every user turn).
_COMPILED: tuple[tuple[str, tuple[re.Pattern[str], ...]], ...] = tuple(
    (kind, tuple(re.compile(p) for p in pats)) for kind, pats in _RULES
)


@dataclass(frozen=True)
class ComplianceEvent:
    """A detected compliance/safety event and the action the caller should take."""

    kind: str  # "opt_out" | "abuse" | "injection"
    action: str  # see ACTION_BY_KIND
    matched: str  # the pattern that fired (for logging/audit)


def detect_compliance_event(text: str) -> ComplianceEvent | None:
    """Return the first compliance event in ``text``, or ``None``.

    Priority: opt_out → abuse → injection. High-precision by design — it should
    not fire on ordinary objections like "no" or "not interested".
    """

    if not text:
        return None
    lowered = text.lower().strip()
    for kind, patterns in _COMPILED:
        for pat in patterns:
            if pat.search(lowered):
                return ComplianceEvent(
                    kind=kind,
                    action=ACTION_BY_KIND[kind],
                    matched=pat.pattern,
                )
    return None
