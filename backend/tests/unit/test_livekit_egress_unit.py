"""Unit tests for LiveKit Egress recording (voice → S3).

Covers:
* LiveKitService.start_room_egress — happy path, LiveKit error
* LiveKitService.stop_egress — happy path, error is swallowed
* TelephonyService._run_livekit_sip_call — egress started on answer,
  stopped on completion, DB updated with S3 key; egress skipped when
  S3 not configured; egress start failure does NOT abort the call.
"""

from __future__ import annotations

import asyncio
import uuid
from contextlib import contextmanager
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch, call as mock_call

import pytest

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# LiveKitService.start_room_egress / stop_egress
# ---------------------------------------------------------------------------


class TestLiveKitEgress:
    """Pure mock tests — no real LiveKit calls."""

    def _make_service(self):
        from modules.livekit.service import LiveKitService

        svc = LiveKitService.__new__(LiveKitService)
        svc._url = "https://fake.livekit.cloud"
        svc._api_key = "key"
        svc._api_secret = "secret"
        svc._lock = asyncio.Lock()
        svc._client = MagicMock()
        return svc

    def test_start_room_egress_returns_egress_id(self):
        svc = self._make_service()
        fake_info = MagicMock()
        fake_info.egress_id = "EG_abc123"

        svc._client.egress.start_room_composite_egress = AsyncMock(
            return_value=fake_info
        )

        egress_id = asyncio.get_event_loop().run_until_complete(
            svc.start_room_egress(
                room_name="test-room",
                s3_key="recordings/org/cam/call-id/room-composite.mp4",
                bucket="tellaigent-voice-recording",
                aws_access_key="AKID",
                aws_secret="SECRET",
                region="eu-west-2",
            )
        )

        assert egress_id == "EG_abc123"
        svc._client.egress.start_room_composite_egress.assert_awaited_once()
        call_arg = svc._client.egress.start_room_composite_egress.call_args.args[0]
        assert call_arg.room_name == "test-room"
        assert call_arg.audio_only is True

    def test_start_room_egress_raises_on_livekit_error(self):
        from modules.livekit.exceptions import LiveKitError

        svc = self._make_service()
        svc._client.egress.start_room_composite_egress = AsyncMock(
            side_effect=Exception("livekit unavailable")
        )

        with pytest.raises(LiveKitError):
            asyncio.get_event_loop().run_until_complete(
                svc.start_room_egress(
                    room_name="test-room",
                    s3_key="recordings/key.mp4",
                    bucket="bucket",
                    aws_access_key="AKID",
                    aws_secret="SECRET",
                    region="eu-west-2",
                )
            )

    def test_stop_egress_calls_stop(self):
        svc = self._make_service()
        svc._client.egress.stop_egress = AsyncMock()

        asyncio.get_event_loop().run_until_complete(svc.stop_egress("EG_abc123"))

        svc._client.egress.stop_egress.assert_awaited_once()

    def test_stop_egress_swallows_errors(self):
        """stop_egress must never raise — it logs and continues."""
        svc = self._make_service()
        svc._client.egress.stop_egress = AsyncMock(
            side_effect=Exception("already stopped")
        )

        # Should not raise
        asyncio.get_event_loop().run_until_complete(svc.stop_egress("EG_gone"))

    def test_start_room_egress_audio_only_default(self):
        """audio_only=True is the default (no video for PSTN calls)."""
        svc = self._make_service()
        fake_info = MagicMock()
        fake_info.egress_id = "EG_audio"
        svc._client.egress.start_room_composite_egress = AsyncMock(
            return_value=fake_info
        )

        asyncio.get_event_loop().run_until_complete(
            svc.start_room_egress(
                room_name="r",
                s3_key="k",
                bucket="b",
                aws_access_key="a",
                aws_secret="s",
                region="eu-west-2",
            )
        )

        req = svc._client.egress.start_room_composite_egress.call_args.args[0]
        assert req.audio_only is True


# ---------------------------------------------------------------------------
# TelephonyService._run_livekit_sip_call — egress integration
# ---------------------------------------------------------------------------


def _make_telephony_service():
    from modules.telephony.service import TelephonyService

    svc = TelephonyService.__new__(TelephonyService)
    svc._twilio = MagicMock()
    svc._livekit = MagicMock()
    svc._registry = MagicMock(stop=AsyncMock())
    return svc


def _fake_db_scope_ctx(row=None):
    @contextmanager
    def _ctx():
        db = MagicMock()
        yield db

    return _ctx


class TestRunLivekitSipCallEgress:
    """Tests that egress recording wires in correctly around the call lifecycle."""

    def _run(self, coro):
        return asyncio.get_event_loop().run_until_complete(coro)

    def _setup_svc(self, *, answered=True, egress_id="EG_test"):
        """Build a service mock with SIP dial + egress mocked."""
        from modules.livekit.service import SipDialResult

        svc = _make_telephony_service()

        sip_result = SipDialResult(
            answered=answered,
            identity="sip-caller",
            sip_call_id="sip:CAtest",
        )
        svc._livekit.create_sip_participant = AsyncMock(return_value=sip_result)
        svc._livekit.start_room_egress = AsyncMock(return_value=egress_id)
        svc._livekit.stop_egress = AsyncMock()
        return svc

    def test_egress_started_and_stopped_on_answered_call(self, monkeypatch):
        """Happy path: egress starts on answer, stops after call ends, DB updated."""
        svc = self._setup_svc()
        call_id = uuid.uuid4()
        org_id = uuid.uuid4()
        camp_id = uuid.uuid4()

        fake_row = MagicMock()
        fake_row.organization_id = org_id
        fake_row.campaign_id = camp_id

        monkeypatch.setattr(
            "modules.telephony.service.settings.LIVEKIT_SIP_OUTBOUND_TRUNK_ID",
            "ST_trunk",
        )
        monkeypatch.setattr(
            "modules.telephony.service.settings.S3_RECORDINGS_BUCKET",
            "tellaigent-voice-recording",
        )
        monkeypatch.setattr(
            "modules.telephony.service.settings.AWS_ACCESS_KEY_ID", "AKID"
        )
        monkeypatch.setattr(
            "modules.telephony.service.settings.AWS_SECRET_ACCESS_KEY", "SECRET"
        )
        monkeypatch.setattr(
            "modules.telephony.service.settings.AWS_REGION", "eu-west-2"
        )

        mock_update = MagicMock()
        mock_event = MagicMock()

        with (
            patch(
                "modules.telephony.service.TelephonyService._apply_status_update",
                return_value=fake_row,
            ),
            patch(
                "modules.telephony.service.TelephonyService._set_sid",
                return_value=fake_row,
            ),
            patch(
                "modules.telephony.service.TelephonyService._fetch_by_id",
                return_value=fake_row,
            ),
            patch(
                "modules.telephony.service.TelephonyService._await_call_end",
                new=AsyncMock(),
            ),
            patch(
                "modules.telephony.service.TelephonyService._record_event",
                new=AsyncMock(),
            ),
            patch("modules.telephony.service._db_scope", _fake_db_scope_ctx()),
            patch(
                "modules.telephony.service.TelephonyCallRepository.get",
                return_value=fake_row,
            ),
            patch(
                "modules.telephony.service.TelephonyCallRepository.update_recording",
            ) as mock_upd,
            patch(
                "modules.telephony.service.TelephonyEventRepository.append",
            ) as mock_evt,
        ):
            self._run(
                svc._run_livekit_sip_call(
                    telephony_call_id=call_id,
                    room_name="test-room",
                    to_number="+15550001234",
                    organization_id=org_id,
                )
            )

        svc._livekit.start_room_egress.assert_awaited_once()
        egress_kwargs = svc._livekit.start_room_egress.call_args.kwargs
        assert egress_kwargs["bucket"] == "tellaigent-voice-recording"
        assert egress_kwargs["region"] == "eu-west-2"
        assert str(call_id) in egress_kwargs["s3_key"]

        svc._livekit.stop_egress.assert_awaited_once_with("EG_test")

        mock_upd.assert_called_once()
        upd_kwargs = mock_upd.call_args.kwargs
        assert upd_kwargs["recording_sid"] == "EG_test"
        assert str(call_id) in upd_kwargs["recording_url"]

        mock_evt.assert_called_once()
        evt_kwargs = mock_evt.call_args.kwargs
        assert evt_kwargs["event_type"] == "recording_uploaded"
        assert evt_kwargs["payload"]["method"] == "livekit_egress"

    def test_egress_skipped_when_s3_not_configured(self, monkeypatch):
        """If S3 bucket is not set, egress must not be started."""
        svc = self._setup_svc()
        call_id = uuid.uuid4()
        fake_row = MagicMock()
        fake_row.organization_id = uuid.uuid4()
        fake_row.campaign_id = uuid.uuid4()

        monkeypatch.setattr(
            "modules.telephony.service.settings.S3_RECORDINGS_BUCKET", ""
        )
        monkeypatch.setattr(
            "modules.telephony.service.settings.AWS_ACCESS_KEY_ID", "AKID"
        )
        monkeypatch.setattr(
            "modules.telephony.service.settings.AWS_SECRET_ACCESS_KEY", "SECRET"
        )

        with (
            patch(
                "modules.telephony.service.TelephonyService._apply_status_update",
                return_value=fake_row,
            ),
            patch(
                "modules.telephony.service.TelephonyService._set_sid",
                return_value=fake_row,
            ),
            patch(
                "modules.telephony.service.TelephonyService._fetch_by_id",
                return_value=fake_row,
            ),
            patch(
                "modules.telephony.service.TelephonyService._await_call_end",
                new=AsyncMock(),
            ),
            patch(
                "modules.telephony.service.TelephonyService._record_event",
                new=AsyncMock(),
            ),
            patch("modules.telephony.service._db_scope", _fake_db_scope_ctx()),
        ):
            self._run(
                svc._run_livekit_sip_call(
                    telephony_call_id=call_id,
                    room_name="test-room",
                    to_number="+15550001234",
                    organization_id=None,
                )
            )

        svc._livekit.start_room_egress.assert_not_awaited()
        svc._livekit.stop_egress.assert_not_awaited()

    def test_egress_start_failure_does_not_abort_call(self, monkeypatch):
        """If egress fails to start, the call must still complete normally."""
        from modules.livekit.exceptions import LiveKitError

        svc = self._setup_svc()
        svc._livekit.start_room_egress = AsyncMock(
            side_effect=LiveKitError("egress unavailable")
        )
        call_id = uuid.uuid4()
        fake_row = MagicMock()
        fake_row.organization_id = uuid.uuid4()
        fake_row.campaign_id = uuid.uuid4()

        monkeypatch.setattr(
            "modules.telephony.service.settings.S3_RECORDINGS_BUCKET",
            "tellaigent-voice-recording",
        )
        monkeypatch.setattr(
            "modules.telephony.service.settings.AWS_ACCESS_KEY_ID", "AKID"
        )
        monkeypatch.setattr(
            "modules.telephony.service.settings.AWS_SECRET_ACCESS_KEY", "SECRET"
        )
        monkeypatch.setattr(
            "modules.telephony.service.settings.AWS_REGION", "eu-west-2"
        )

        status_updates = []

        with (
            patch(
                "modules.telephony.service.TelephonyService._apply_status_update",
                side_effect=lambda **kw: status_updates.append(kw["status"]) or fake_row,
            ),
            patch(
                "modules.telephony.service.TelephonyService._set_sid",
                return_value=fake_row,
            ),
            patch(
                "modules.telephony.service.TelephonyService._fetch_by_id",
                return_value=fake_row,
            ),
            patch(
                "modules.telephony.service.TelephonyService._await_call_end",
                new=AsyncMock(),
            ),
            patch(
                "modules.telephony.service.TelephonyService._record_event",
                new=AsyncMock(),
            ),
            patch("modules.telephony.service._db_scope", _fake_db_scope_ctx()),
        ):
            self._run(
                svc._run_livekit_sip_call(
                    telephony_call_id=call_id,
                    room_name="test-room",
                    to_number="+15550001234",
                    organization_id=None,
                )
            )

        # Call still reaches "completed" even though egress failed
        assert "completed" in status_updates
        svc._livekit.stop_egress.assert_not_awaited()
