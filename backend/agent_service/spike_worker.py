"""Phase 2 spike — a standalone LiveKit Agents worker (NO booking yet).

Purpose (ADR 0002 / migration spec §4.2): validate native turn detection + VAD +
clean interruption + noise cancellation on a real call, before building the full
agent. This proves the framework solves "can't interrupt / talks over the user".

It is fully separate from the running backend — it joins a LiveKit room as the
`AgentSession` participant and does STT -> LLM -> TTS. Nothing here touches the
backend process or its booking logic.

Run with the AGENT venv (not the backend venv):

  # Local mic test in your terminal (fastest way to feel interruption):
  venv/alex-agent/bin/python backend/agent_service/spike_worker.py console

  # Connect to LiveKit Cloud as a worker (then dispatch it to a room / call):
  venv/alex-agent/bin/python backend/agent_service/spike_worker.py dev

Keys are read from backend/.env (LiveKit + Deepgram + OpenAI + ElevenLabs).
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from livekit.agents import (
    Agent,
    AgentSession,
    JobContext,
    RoomInputOptions,
    TurnHandlingOptions,
    WorkerOptions,
    cli,
    inference,
)
from livekit.plugins import deepgram, elevenlabs, noise_cancellation, openai

# The provider plugins and the LiveKit worker read credentials from os.environ;
# pydantic-settings does NOT populate os.environ, so load backend/.env explicitly.
_BACKEND_ENV = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_BACKEND_ENV)

# Model-based turn detector (LiveKit inference) gives the best end-of-turn calls.
# If your LiveKit project doesn't have inference enabled, set this False to fall
# back to the bundled Silero VAD's own turn detection (still real interruption).
USE_MODEL_TURN_DETECTOR = True

# Defaults mirror the current playbook so the spike sounds like the live agent.
ELEVEN_VOICE_ID = "exsUS4vynmxd379XN4yO"  # "Bella"
ELEVEN_MODEL = "eleven_turbo_v2_5"
DEEPGRAM_MODEL = "nova-3"
OPENAI_MODEL = "gpt-4o"


def _require(name: str) -> str:
    """Fail loud and early if a required credential is missing (rule 4)."""
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(
            f"{name} is required for the agent worker — set it in {_BACKEND_ENV}"
        )
    return value


class SpikeAgent(Agent):
    def __init__(self) -> None:
        super().__init__(
            instructions=(
                "You are Sarah, a friendly, concise SDR for Aifficient. Speak naturally "
                "and briefly, like a real phone call — one short question at a time, and "
                "let the caller interrupt you. Do not use any formatting, emojis, or symbols."
            )
        )


async def entrypoint(ctx: JobContext) -> None:
    await ctx.connect()

    # Non-deprecated turn config (the bare turn_detection=/allow_interruptions= args
    # are deprecated in 1.6 → use turn_handling). Interruptions are on by default;
    # bundled Silero VAD is the default (no explicit vad=). Add the native
    # model-based turn detector on top when enabled.
    turn_handling: TurnHandlingOptions = {}
    if USE_MODEL_TURN_DETECTOR:
        turn_handling["turn_detection"] = inference.TurnDetector()

    session = AgentSession(
        stt=deepgram.STT(
            model=DEEPGRAM_MODEL, language="en", api_key=_require("DEEPGRAM_API_KEY")
        ),
        llm=openai.LLM(model=OPENAI_MODEL, api_key=_require("OPENAI_API_KEY")),
        tts=elevenlabs.TTS(
            voice_id=ELEVEN_VOICE_ID,
            model=ELEVEN_MODEL,
            api_key=_require("ELEVENLABS_API_KEY"),
        ),
        turn_handling=turn_handling,
    )

    await session.start(
        agent=SpikeAgent(),
        room=ctx.room,
        room_input_options=RoomInputOptions(
            # Krisp/BVC echo + noise cancellation, telephony variant for SIP audio.
            noise_cancellation=noise_cancellation.BVCTelephony(),
        ),
    )

    await session.generate_reply(
        instructions="Greet the caller warmly as Sarah and ask how you can help today."
    )


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))
