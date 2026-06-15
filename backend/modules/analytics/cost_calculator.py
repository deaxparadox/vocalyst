"""API cost calculation for cost-per-meeting analytics.

Applies fixed per-unit rates to usage counts captured during calls
(tokens, characters, duration seconds) and returns a per-service
cost breakdown in USD.

Rates are pilot-phase estimates from the product pricing table.
Override via environment variables or settings if rates change.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from config.settings import settings


# ---------------------------------------------------------------------------
# Rate constants (USD)
# ---------------------------------------------------------------------------

# GPT-4o pricing (May 2024 public rates)
OPENAI_INPUT_RATE_PER_TOKEN: float = getattr(settings, "COST_OPENAI_INPUT_PER_TOKEN", 0.000005)
OPENAI_OUTPUT_RATE_PER_TOKEN: float = getattr(settings, "COST_OPENAI_OUTPUT_PER_TOKEN", 0.000015)

# ElevenLabs Starter plan: $0.30 / 1K chars
ELEVENLABS_RATE_PER_CHAR: float = getattr(settings, "COST_ELEVENLABS_PER_CHAR", 0.0003)

# Deepgram Nova-2: $0.0043 / minute → per second
DEEPGRAM_RATE_PER_SECOND: float = getattr(settings, "COST_DEEPGRAM_PER_SECOND", 0.0043 / 60)

# LiveKit Cloud: $0.002 / participant-minute (1 participant) → per second
LIVEKIT_RATE_PER_SECOND: float = getattr(settings, "COST_LIVEKIT_PER_SECOND", 0.002 / 60)

# Twilio outbound US: $0.0085 / minute — used as fallback when actual
# price is not available from the completed webhook.
TWILIO_RATE_PER_SECOND: float = getattr(settings, "COST_TWILIO_PER_SECOND", 0.0085 / 60)


# ---------------------------------------------------------------------------
# DTOs
# ---------------------------------------------------------------------------


@dataclass
class ServiceCostBreakdown:
    """USD cost attributed to each third-party service for one aggregation unit."""

    openai_usd: float = 0.0
    elevenlabs_usd: float = 0.0
    deepgram_usd: float = 0.0
    livekit_usd: float = 0.0
    twilio_usd: float = 0.0

    @property
    def total_usd(self) -> float:
        return (
            self.openai_usd
            + self.elevenlabs_usd
            + self.deepgram_usd
            + self.livekit_usd
            + self.twilio_usd
        )

    def __add__(self, other: "ServiceCostBreakdown") -> "ServiceCostBreakdown":
        return ServiceCostBreakdown(
            openai_usd=self.openai_usd + other.openai_usd,
            elevenlabs_usd=self.elevenlabs_usd + other.elevenlabs_usd,
            deepgram_usd=self.deepgram_usd + other.deepgram_usd,
            livekit_usd=self.livekit_usd + other.livekit_usd,
            twilio_usd=self.twilio_usd + other.twilio_usd,
        )

    def to_dict(self) -> dict:
        return {
            "openai_usd": round(self.openai_usd, 6),
            "elevenlabs_usd": round(self.elevenlabs_usd, 6),
            "deepgram_usd": round(self.deepgram_usd, 6),
            "livekit_usd": round(self.livekit_usd, 6),
            "twilio_usd": round(self.twilio_usd, 6),
            "total_usd": round(self.total_usd, 6),
        }


# ---------------------------------------------------------------------------
# Calculator
# ---------------------------------------------------------------------------


def compute_call_cost(
    *,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    assistant_chars: int = 0,
    duration_seconds: int = 0,
    twilio_price_usd: float | None = None,
) -> ServiceCostBreakdown:
    """Compute the cost breakdown for a single call.

    Args:
        prompt_tokens: OpenAI input tokens consumed.
        completion_tokens: OpenAI output tokens consumed.
        assistant_chars: Characters of AI-generated text sent to TTS.
        duration_seconds: Call wall-clock duration (used for Deepgram + LiveKit).
        twilio_price_usd: Actual billed Twilio cost (absolute value, positive).
            Falls back to the per-second rate when ``None``.
    """
    openai_usd = (
        prompt_tokens * OPENAI_INPUT_RATE_PER_TOKEN
        + completion_tokens * OPENAI_OUTPUT_RATE_PER_TOKEN
    )
    elevenlabs_usd = assistant_chars * ELEVENLABS_RATE_PER_CHAR
    deepgram_usd = duration_seconds * DEEPGRAM_RATE_PER_SECOND
    livekit_usd = duration_seconds * LIVEKIT_RATE_PER_SECOND
    twilio_usd = (
        abs(twilio_price_usd)
        if twilio_price_usd is not None
        else duration_seconds * TWILIO_RATE_PER_SECOND
    )
    return ServiceCostBreakdown(
        openai_usd=openai_usd,
        elevenlabs_usd=elevenlabs_usd,
        deepgram_usd=deepgram_usd,
        livekit_usd=livekit_usd,
        twilio_usd=twilio_usd,
    )


def compute_aggregated_cost(
    *,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    assistant_chars: int = 0,
    total_duration_seconds: int = 0,
    total_twilio_usd: float = 0.0,
) -> ServiceCostBreakdown:
    """Compute the cost breakdown for an aggregated group of calls (e.g. a campaign).

    Used by the repository when we already have pre-aggregated sums from SQL.
    ``total_twilio_usd`` is the SUM of actual billed costs; no fallback applied.
    """
    return ServiceCostBreakdown(
        openai_usd=prompt_tokens * OPENAI_INPUT_RATE_PER_TOKEN
        + completion_tokens * OPENAI_OUTPUT_RATE_PER_TOKEN,
        elevenlabs_usd=assistant_chars * ELEVENLABS_RATE_PER_CHAR,
        deepgram_usd=total_duration_seconds * DEEPGRAM_RATE_PER_SECOND,
        livekit_usd=total_duration_seconds * LIVEKIT_RATE_PER_SECOND,
        twilio_usd=total_twilio_usd
        if total_twilio_usd
        else total_duration_seconds * TWILIO_RATE_PER_SECOND,
    )
