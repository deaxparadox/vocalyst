"""FastAPI dependencies for the STT module."""

from __future__ import annotations

from modules.livekit.dependencies import get_livekit_service
from modules.stt.deepgram_client import DeepgramSTT
from modules.stt.streamer import STTStreamer

_stt: DeepgramSTT | None = None
_streamer: STTStreamer | None = None
_phone_streamer: STTStreamer | None = None


def get_stt() -> DeepgramSTT:
    """Process-wide :class:`DeepgramSTT` singleton."""

    global _stt
    if _stt is None:
        _stt = DeepgramSTT()
    return _stt


def get_stt_streamer() -> STTStreamer:
    """Process-wide :class:`STTStreamer` for browser / default sessions."""

    global _streamer
    if _streamer is None:
        _streamer = STTStreamer(stt=get_stt(), livekit=get_livekit_service())
    return _streamer


def get_phone_stt_streamer() -> STTStreamer:
    """STT streamer with conservative PSTN endpointing thresholds."""

    global _phone_streamer
    if _phone_streamer is None:
        _phone_streamer = STTStreamer(
            stt=get_stt(),
            livekit=get_livekit_service(),
            default_phone_mode=True,
        )
    return _phone_streamer


def reset_stt_singletons() -> None:
    """Test helper — drops both singletons so the next call rebuilds them."""

    global _stt, _streamer, _phone_streamer
    _stt = None
    _streamer = None
    _phone_streamer = None
