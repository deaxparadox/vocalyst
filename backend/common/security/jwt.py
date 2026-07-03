from datetime import datetime
from datetime import timedelta

from jose import jwt
from jose import JWTError

from config.settings import settings


def create_token(
    user_id: str,
    organization_id: str,
):
    """Mint an access token pinned to a specific organization.

    ``organization_id`` is required: the whole point of carrying it here
    is that "which org is this request for" gets decided once, explicitly,
    at login/switch time — never silently re-derived per request. See
    docs/INCIDENT_REPORT_2026-07-02.md for why that re-derivation was
    dangerous.
    """

    payload = {
        "sub": user_id,
        "organization_id": organization_id,
        "exp": datetime.utcnow()
        + timedelta(
            minutes=settings.JWT_EXPIRE_MINUTES
        ),
    }

    return jwt.encode(
        payload,
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )


def decode_token(
    token: str,
):

    try:

        return jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[
                settings.JWT_ALGORITHM
            ],
        )

    except JWTError:

        return None


def create_refresh_token(
    user_id,
):

    payload = {
        "sub":
        user_id,

        "type":
        "refresh",

        "exp":
        datetime.utcnow()
        + timedelta(
            days=30
        ),
    }

    return jwt.encode(
        payload,
        settings.JWT_SECRET,
        algorithm=
        settings.JWT_ALGORITHM,
    )