"""Signed, expiring `state` values for OAuth authorization-code flows.

An OAuth `state` parameter that is just ``f"{user_id}:{org_id}"`` can be
forged by anyone who can guess an org UUID — nothing about it is bound to
the session that requested it. Signing it with the app's existing JWT
secret makes it tamper-evident and time-limited, so a callback can trust
the `(user_id, org_id)` pair it decodes without re-deriving it from
unauthenticated input.

Deliberately does NOT use the ``sub`` claim for the user id, even though
it's signed with the same secret as real access/refresh tokens.
``common.security.dependencies.get_current_user`` accepts any
``JWT_SECRET``-signed token that isn't explicitly ``type: "refresh"`` — it
has no notion of this token's ``purpose``. A state value transits through
URLs (the authorization redirect, the callback query string) and can end
up in browser history or server access logs; if one leaked and still used
``sub``, it would decode as a normal bearer credential wherever an
endpoint depends on ``get_current_user`` alone (e.g. ``/auth/me``), since
every such handler keys off ``current_user["sub"]``. Naming the claim
something else means a leaked state token can't be replayed as identity
elsewhere — it becomes useless (a ``KeyError``) to any handler expecting
a real session token, without having to change shared auth code.

The ``provider`` argument is folded into the signed ``purpose`` claim so a
state minted for one email provider's OAuth flow (e.g. Gmail) cannot be
redeemed at another provider's callback (e.g. Microsoft) — each provider
gets its own callback route and needs its own binding. It defaults to
``"gmail"`` so existing call sites are unaffected.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from jose import JWTError, jwt

from config.settings import settings

_TTL_MINUTES = 10


def sign_oauth_state(user_id: str, org_id: str, provider: str = "gmail") -> str:
    """Return a signed, short-lived state token binding ``user_id`` to ``org_id``."""
    payload = {
        "uid": user_id,
        "org_id": org_id,
        "purpose": f"{provider}_oauth_state",
        "exp": datetime.utcnow() + timedelta(minutes=_TTL_MINUTES),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def verify_oauth_state(state: str, provider: str = "gmail") -> tuple[str, str]:
    """Decode and validate a state token, returning ``(user_id, org_id)``.

    Raises ``ValueError`` — and only ``ValueError`` — for any invalid input:
    missing, expired, tampered with, signed for a different provider/purpose,
    or not even a well-formed string. Callers rely on this narrow contract to
    turn a bad state into a graceful redirect rather than a 500.
    """
    try:
        payload = jwt.decode(state, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except JWTError as exc:
        raise ValueError("invalid or expired oauth state") from exc
    except (AttributeError, TypeError) as exc:
        # jose expects a string and calls str methods (e.g. rsplit) on it
        # internally without checking first — None or a non-string value
        # raises AttributeError/TypeError instead of JWTError.
        raise ValueError("oauth state is not a valid token") from exc

    if payload.get("purpose") != f"{provider}_oauth_state":
        raise ValueError("oauth state has the wrong purpose")

    user_id = payload.get("uid")
    org_id = payload.get("org_id")
    if not user_id or not org_id:
        raise ValueError("oauth state is missing required claims")

    return user_id, org_id
