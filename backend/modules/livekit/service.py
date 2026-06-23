"""LiveKit server SDK wrapper.

This is the single place that talks to the LiveKit control plane. It is
fully async and treats the SDK client as a long-lived resource that is
created once per process and shared across requests.

Responsibilities
----------------
* Lifecycle: lazy construction and graceful shutdown of the underlying
  ``livekit.api.LiveKitAPI`` client.
* Rooms: create / list / get / delete.
* Tokens: mint short-lived JWTs with explicit ``VideoGrants``.
* Error translation: raw SDK errors are converted into module-specific
  exceptions so callers (router, transport) get a stable contract.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import AsyncIterator

from livekit import api as lkapi

from common.logging import get_logger
from config.settings import settings
from modules.livekit.exceptions import (
    LiveKitConfigError,
    LiveKitError,
    RoomAlreadyExistsError,
    RoomNotFoundError,
    TokenGenerationError,
)
from modules.livekit.schema import (
    CreateRoomRequest,
    RoomResponse,
    TokenRequest,
    TokenResponse,
)

log = get_logger("livekit.service")


class LiveKitService:
    """Async wrapper around the LiveKit server SDK.

    Instances are intended to be created once per process (see
    ``dependencies.get_livekit_service``) and reused across requests.
    The underlying gRPC/HTTP client is lazily constructed on first use.
    """

    def __init__(
        self,
        *,
        url: str | None = None,
        api_key: str | None = None,
        api_secret: str | None = None,
    ) -> None:
        self._url = url or settings.LIVEKIT_URL
        self._api_key = api_key or settings.LIVEKIT_API_KEY
        self._api_secret = api_secret or settings.LIVEKIT_API_SECRET

        if not (self._url and self._api_key and self._api_secret):
            raise LiveKitConfigError(
                "LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET must be set",
            )

        self._client: lkapi.LiveKitAPI | None = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # Client lifecycle
    # ------------------------------------------------------------------

    @property
    def url(self) -> str:
        return self._url

    async def _get_client(self) -> lkapi.LiveKitAPI:
        if self._client is not None:
            return self._client

        async with self._lock:
            if self._client is None:
                # The LiveKit server SDK accepts the HTTP(S) variant of the URL.
                http_url = self._url.replace("ws://", "http://").replace(
                    "wss://", "https://"
                )
                self._client = lkapi.LiveKitAPI(
                    url=http_url,
                    api_key=self._api_key,
                    api_secret=self._api_secret,
                )
                log.info("livekit.client.initialised", url=http_url)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            try:
                await self._client.aclose()
            except Exception:  # pragma: no cover - defensive
                log.exception("livekit.client.close_failed")
            finally:
                self._client = None
                log.info("livekit.client.closed")

    # ------------------------------------------------------------------
    # Agent dispatch (ADR 0002 / Phase 4)
    # ------------------------------------------------------------------

    async def dispatch_agent(
        self, *, agent_name: str, room: str, metadata: str = ""
    ) -> None:
        """Explicitly dispatch a named LiveKit Agents worker into ``room``.

        Used by the telephony path to route a dialed call to the separate agent
        worker instead of the in-process agent. ``metadata`` is an opaque string
        (we pass JSON) delivered to the worker as ``ctx.job.metadata``.
        """

        client = await self._get_client()
        await client.agent_dispatch.create_dispatch(
            lkapi.CreateAgentDispatchRequest(
                agent_name=agent_name, room=room, metadata=metadata
            )
        )
        log.info("livekit.agent_dispatch.created", room=room, agent_name=agent_name)

    # ------------------------------------------------------------------
    # Rooms
    # ------------------------------------------------------------------

    async def create_room(self, data: CreateRoomRequest) -> RoomResponse:
        client = await self._get_client()

        req = lkapi.CreateRoomRequest(
            name=data.name,
            empty_timeout=(
                data.empty_timeout
                if data.empty_timeout is not None
                else settings.LIVEKIT_DEFAULT_EMPTY_TIMEOUT
            ),
            max_participants=(
                data.max_participants
                if data.max_participants is not None
                else settings.LIVEKIT_DEFAULT_MAX_PARTICIPANTS
            ),
            metadata=data.metadata or "",
        )

        try:
            room = await client.room.create_room(req)
        except Exception as exc:  # SDK exposes TwirpError + others
            message = str(exc).lower()
            if "already" in message and "exists" in message:
                log.warning("livekit.room.exists", name=data.name)
                raise RoomAlreadyExistsError(
                    f"Room '{data.name}' already exists"
                ) from exc
            log.exception("livekit.room.create_failed", name=data.name)
            raise LiveKitError(f"failed to create room: {exc}") from exc

        log.info("livekit.room.created", name=room.name, sid=room.sid)
        # Greppable lifecycle marker: pairs with AGENT_JOINED_ROOM /
        # FIRST_TTS_GENERATED so one search traces room -> agent -> audio.
        log.info("LIVEKIT_ROOM_CREATED", room=room.name, sid=room.sid)
        return _room_to_response(room)

    async def list_rooms(self, names: list[str] | None = None) -> list[RoomResponse]:
        client = await self._get_client()
        req = lkapi.ListRoomsRequest(names=names or [])
        try:
            resp = await client.room.list_rooms(req)
        except Exception as exc:
            log.exception("livekit.room.list_failed")
            raise LiveKitError(f"failed to list rooms: {exc}") from exc
        return [_room_to_response(r) for r in resp.rooms]

    async def get_room(self, name: str) -> RoomResponse:
        rooms = await self.list_rooms(names=[name])
        if not rooms:
            raise RoomNotFoundError(f"Room '{name}' not found")
        return rooms[0]

    async def delete_room(self, name: str) -> None:
        client = await self._get_client()
        try:
            await client.room.delete_room(lkapi.DeleteRoomRequest(room=name))
        except Exception as exc:
            message = str(exc).lower()
            if "not found" in message or "does not exist" in message:
                raise RoomNotFoundError(f"Room '{name}' not found") from exc
            log.exception("livekit.room.delete_failed", name=name)
            raise LiveKitError(f"failed to delete room: {exc}") from exc
        log.info("livekit.room.deleted", name=name)

    async def list_participant_identities(self, room_name: str) -> list[str]:
        """Return identities of participants currently in ``room_name``.

        Returns an empty list if the room is gone. Used to detect when the
        PSTN caller hangs up (their SIP participant disappears).
        """

        client = await self._get_client()
        try:
            resp = await client.room.list_participants(
                lkapi.ListParticipantsRequest(room=room_name)
            )
        except Exception as exc:  # noqa: BLE001
            message = str(exc).lower()
            if "not found" in message or "does not exist" in message:
                return []
            log.warning(
                "livekit.room.list_participants_failed",
                room=room_name,
                error=str(exc),
            )
            return []
        return [p.identity for p in resp.participants]

    # ------------------------------------------------------------------
    # SIP (LiveKit-originated outbound calls)
    # ------------------------------------------------------------------

    async def create_sip_participant(
        self,
        *,
        room_name: str,
        to_number: str,
        trunk_id: str,
        identity: str = "sip-caller",
        display_name: str | None = None,
        ring_timeout_seconds: float | None = None,
        wait_until_answered: bool = True,
    ) -> "SipDialResult":
        """Dial ``to_number`` over the LiveKit outbound SIP trunk and drop
        the resulting PSTN participant into ``room_name``.

        When ``wait_until_answered`` is True this blocks until the callee
        answers (or the call fails), so the caller can map the SIP status
        to a row update. LiveKit raises on non-answer; we translate the
        SIP status code into a ``SipDialResult`` instead of bubbling the
        raw twirp error where possible.
        """

        client = await self._get_client()
        ring = ring_timeout_seconds or settings.LIVEKIT_SIP_RING_TIMEOUT_SECONDS
        field_names = {
            f.name for f in lkapi.CreateSIPParticipantRequest.DESCRIPTOR.fields
        }
        req_kwargs: dict = {
            "sip_trunk_id": trunk_id,
            "sip_call_to": to_number,
            "room_name": room_name,
            "participant_identity": identity,
            "participant_name": display_name or identity,
            "play_dialtone": False,
        }
        if "wait_until_answered" in field_names:
            req_kwargs["wait_until_answered"] = wait_until_answered
        elif wait_until_answered:
            log.warning(
                "livekit.sip.wait_until_answered_unsupported",
                room=room_name,
                hint="upgrade livekit-api to >=1.1.0",
            )
        req = lkapi.CreateSIPParticipantRequest(**req_kwargs)
        # ``ringing_timeout`` is a protobuf Duration; set it if supported.
        if "ringing_timeout" in field_names:
            try:
                req.ringing_timeout.FromSeconds(int(ring))
            except Exception:  # pragma: no cover - older SDKs
                pass

        try:
            info = await client.sip.create_sip_participant(req)
        except Exception as exc:  # noqa: BLE001 - translate to result
            status = _extract_sip_status(exc)
            log.warning(
                "livekit.sip.create_participant_failed",
                room=room_name,
                to=to_number,
                trunk=trunk_id,
                status=status,
                error=str(exc),
            )
            return SipDialResult(
                answered=False,
                identity=identity,
                sip_status_code=status,
                error=str(exc),
            )

        log.info(
            "livekit.sip.create_participant",
            room=room_name,
            to=to_number,
            trunk=trunk_id,
            participant=getattr(info, "participant_identity", identity),
            sip_call_id=getattr(info, "sip_call_id", None),
        )
        return SipDialResult(
            answered=True,
            identity=getattr(info, "participant_identity", identity),
            sip_call_id=getattr(info, "sip_call_id", None),
            participant_id=getattr(info, "participant_id", None),
        )

    # ------------------------------------------------------------------
    # Egress (room recording → S3)
    # ------------------------------------------------------------------

    async def start_room_egress(
        self,
        *,
        room_name: str,
        s3_key: str,
        bucket: str,
        aws_access_key: str,
        aws_secret: str,
        region: str,
        audio_only: bool = True,
    ) -> str:
        """Start a room-composite egress that writes the call audio directly to S3.

        Returns the ``egress_id`` that must be passed to :meth:`stop_egress`
        when the call ends.  Raises :exc:`LiveKitError` on failure.
        """
        client = await self._get_client()

        s3_upload = lkapi.S3Upload(
            access_key=aws_access_key,
            secret=aws_secret,
            region=region,
            bucket=bucket,
        )
        file_output = lkapi.EncodedFileOutput(
            filepath=s3_key,
            file_type=lkapi.EncodedFileType.OGG,
            s3=s3_upload,
        )
        req = lkapi.RoomCompositeEgressRequest(
            room_name=room_name,
            audio_only=audio_only,
            file_outputs=[file_output],
        )

        try:
            info = await client.egress.start_room_composite_egress(req)
        except Exception as exc:
            log.exception(
                "livekit.egress.start_failed",
                room=room_name,
                s3_key=s3_key,
            )
            raise LiveKitError(f"failed to start egress: {exc}") from exc

        egress_id: str = info.egress_id
        log.info(
            "livekit.egress.started",
            room=room_name,
            egress_id=egress_id,
            bucket=bucket,
            s3_key=s3_key,
        )
        return egress_id

    async def stop_egress(self, egress_id: str) -> None:
        """Stop an active egress (best-effort — logs on failure, never raises)."""
        client = await self._get_client()
        try:
            await client.egress.stop_egress(
                lkapi.StopEgressRequest(egress_id=egress_id)
            )
            log.info("livekit.egress.stopped", egress_id=egress_id)
        except Exception as exc:  # noqa: BLE001
            log.warning(
                "livekit.egress.stop_failed",
                egress_id=egress_id,
                error=str(exc),
            )

    # ------------------------------------------------------------------
    # Tokens
    # ------------------------------------------------------------------

    def generate_token(self, data: TokenRequest) -> TokenResponse:
        """Mint a JWT for a participant to join a specific room.

        This is synchronous because token signing is CPU-only.
        """

        try:
            ttl_minutes = data.ttl_minutes or settings.LIVEKIT_TOKEN_TTL_MINUTES
            ttl = timedelta(minutes=ttl_minutes)
            expires_at = datetime.now(timezone.utc) + ttl

            grants = lkapi.VideoGrants(
                room_join=True,
                room=data.room,
                can_publish=data.can_publish,
                can_subscribe=data.can_subscribe,
                can_publish_data=data.can_publish_data,
            )

            token = (
                lkapi.AccessToken(self._api_key, self._api_secret)
                .with_identity(data.identity)
                .with_name(data.name or data.identity)
                .with_grants(grants)
                .with_ttl(ttl)
            )
            if data.metadata:
                token = token.with_metadata(data.metadata)

            jwt = token.to_jwt()
        except Exception as exc:
            log.exception(
                "livekit.token.failed",
                room=data.room,
                identity=data.identity,
            )
            raise TokenGenerationError(f"failed to generate token: {exc}") from exc

        log.info(
            "livekit.token.minted",
            room=data.room,
            identity=data.identity,
            ttl_minutes=ttl_minutes,
        )
        return TokenResponse(
            token=jwt,
            url=self._url,
            room=data.room,
            identity=data.identity,
            expires_at=expires_at,
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


@dataclass
class SipDialResult:
    """Outcome of a LiveKit-originated SIP dial."""

    answered: bool
    identity: str
    sip_call_id: str | None = None
    participant_id: str | None = None
    sip_status_code: int | None = None
    error: str | None = None


def _extract_sip_status(exc: Exception) -> int | None:
    """Best-effort SIP status code from a LiveKit/twirp error."""

    for attr in ("sip_status_code", "code", "status"):
        val = getattr(exc, attr, None)
        if isinstance(val, int):
            return val
    text = str(exc)
    for token in ("486", "603", "480", "404", "408", "487", "503"):
        if token in text:
            return int(token)
    return None


def _room_to_response(room) -> RoomResponse:
    return RoomResponse(
        sid=getattr(room, "sid", None) or None,
        name=room.name,
        empty_timeout=int(getattr(room, "empty_timeout", 0) or 0),
        max_participants=int(getattr(room, "max_participants", 0) or 0),
        creation_time=int(getattr(room, "creation_time", 0) or 0) or None,
        num_participants=int(getattr(room, "num_participants", 0) or 0),
        metadata=getattr(room, "metadata", None) or None,
    )


@asynccontextmanager
async def livekit_service_scope() -> AsyncIterator[LiveKitService]:
    """Convenience scope for scripts / workers that need a one-shot service."""

    svc = LiveKitService()
    try:
        yield svc
    finally:
        await svc.aclose()
