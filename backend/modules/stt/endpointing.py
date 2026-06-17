"""Deepgram endpointing resolution for browser vs PSTN phone calls.

Deepgram fires a ``FINAL`` transcript after ``endpointing`` milliseconds of
silence at the end of an utterance. Phone callers pause longer between
phrases and over lossy PSTN lines, so we use more conservative thresholds
on telephony sessions than in browser test rooms.
"""

from __future__ import annotations

from dataclasses import dataclass

from config.settings import settings


@dataclass(frozen=True)
class EndpointingConfig:
    """Resolved Deepgram live-session endpointing parameters."""

    endpointing_ms: int
    utterance_end_ms: int
    phone_mode: bool


def resolve_endpointing(*, phone_mode: bool) -> EndpointingConfig:
    """Return endpointing values for the given session mode."""

    if phone_mode:
        return EndpointingConfig(
            endpointing_ms=settings.DEEPGRAM_PHONE_ENDPOINTING_MS,
            utterance_end_ms=settings.DEEPGRAM_PHONE_UTTERANCE_END_MS,
            phone_mode=True,
        )
    return EndpointingConfig(
        endpointing_ms=settings.DEEPGRAM_ENDPOINTING_MS,
        utterance_end_ms=settings.DEEPGRAM_UTTERANCE_END_MS,
        phone_mode=False,
    )


def silence_would_end_utterance(
    pause_ms: int, *, endpointing_ms: int
) -> bool:
    """True when a contiguous silence gap meets the endpointing threshold.

    Used in unit tests to document before/after turn-detection behaviour
    without calling the live Deepgram API.
    """

    return pause_ms >= endpointing_ms
