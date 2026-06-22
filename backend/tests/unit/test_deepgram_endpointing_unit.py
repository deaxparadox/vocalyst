"""Unit tests for Deepgram endpointing (browser vs phone turn detection)."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from config.settings import settings
from modules.stt.endpointing import (
    EndpointingConfig,
    resolve_endpointing,
    silence_would_end_utterance,
)


class ResolveEndpointingTests(unittest.TestCase):
    def test_browser_defaults_are_responsive(self):
        cfg = resolve_endpointing(phone_mode=False)
        self.assertEqual(cfg.endpointing_ms, settings.DEEPGRAM_ENDPOINTING_MS)
        self.assertEqual(cfg.utterance_end_ms, settings.DEEPGRAM_UTTERANCE_END_MS)
        self.assertFalse(cfg.phone_mode)
        self.assertEqual(cfg.endpointing_ms, 300)
        self.assertEqual(cfg.utterance_end_ms, 1000)

    def test_phone_defaults_are_conservative(self):
        cfg = resolve_endpointing(phone_mode=True)
        self.assertEqual(cfg.endpointing_ms, settings.DEEPGRAM_PHONE_ENDPOINTING_MS)
        self.assertEqual(
            cfg.utterance_end_ms, settings.DEEPGRAM_PHONE_UTTERANCE_END_MS
        )
        self.assertTrue(cfg.phone_mode)
        # Conservative phone endpointing: 750ms proved too aggressive (cut the
        # caller off on natural pauses), so the default is 1200ms / 2500ms.
        # Phone thresholds must stay clearly above the browser defaults.
        self.assertGreaterEqual(cfg.endpointing_ms, 1000)
        self.assertLessEqual(cfg.endpointing_ms, 1500)
        self.assertGreater(cfg.endpointing_ms, settings.DEEPGRAM_ENDPOINTING_MS)
        self.assertGreaterEqual(cfg.utterance_end_ms, 2000)
        self.assertLessEqual(cfg.utterance_end_ms, 3000)

    def test_custom_env_overrides(self):
        with patch.object(settings, "DEEPGRAM_PHONE_ENDPOINTING_MS", 800):
            with patch.object(settings, "DEEPGRAM_PHONE_UTTERANCE_END_MS", 2000):
                cfg = resolve_endpointing(phone_mode=True)
        self.assertEqual(cfg.endpointing_ms, 800)
        self.assertEqual(cfg.utterance_end_ms, 2000)


class PauseBehaviorTests(unittest.TestCase):
    """Document before/after FINAL timing for natural mid-sentence pauses."""

    BROWSER_EP = 300
    PHONE_EP = 750

    def test_natural_pause_500ms_browser_would_end_turn(self):
        """Before fix (phone used 300ms): a 500ms breath triggers FINAL."""
        self.assertTrue(
            silence_would_end_utterance(500, endpointing_ms=self.BROWSER_EP)
        )

    def test_natural_pause_500ms_phone_holds_turn(self):
        """After fix (phone 750ms): same 500ms pause keeps the turn open."""
        self.assertFalse(
            silence_would_end_utterance(500, endpointing_ms=self.PHONE_EP)
        )

    def test_long_sentence_brief_400ms_gap_phone_holds(self):
        """'I was wondering… if you had a moment' — 400ms gap mid-sentence."""
        self.assertFalse(
            silence_would_end_utterance(400, endpointing_ms=self.PHONE_EP)
        )
        self.assertTrue(
            silence_would_end_utterance(400, endpointing_ms=self.BROWSER_EP)
        )

    def test_genuine_turn_end_900ms_phone_finalizes(self):
        """Caller finished speaking — 900ms silence should close the turn."""
        self.assertTrue(
            silence_would_end_utterance(900, endpointing_ms=self.PHONE_EP)
        )

    def test_browser_still_finalizes_on_short_pause(self):
        """Browser rooms keep low-latency hand-off for dev / barge-in tests."""
        self.assertTrue(
            silence_would_end_utterance(350, endpointing_ms=self.BROWSER_EP)
        )
        self.assertFalse(
            silence_would_end_utterance(350, endpointing_ms=self.PHONE_EP)
        )


class PhoneSTTStreamerWiringTests(unittest.TestCase):
    def test_phone_streamer_uses_default_phone_mode(self):
        from modules.stt.dependencies import get_phone_stt_streamer, reset_stt_singletons
        from modules.stt.streamer import STTStreamer

        reset_stt_singletons()
        streamer = get_phone_stt_streamer()
        self.assertIsInstance(streamer, STTStreamer)
        self.assertTrue(streamer._default_phone_mode)

    def test_browser_streamer_uses_default_browser_mode(self):
        from modules.stt.dependencies import get_stt_streamer, reset_stt_singletons

        reset_stt_singletons()
        streamer = get_stt_streamer()
        self.assertFalse(streamer._default_phone_mode)


if __name__ == "__main__":
    unittest.main(verbosity=2)
