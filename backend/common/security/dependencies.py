from fastapi import Depends
from fastapi import HTTPException

from fastapi.security import (
    HTTPBearer,
)

from common.security.jwt import (
    decode_token,
)


bearer = HTTPBearer()


def get_current_user(

    token=Depends(
        bearer
    ),

):

    payload = decode_token(
        token.credentials
    )

    if not payload:

        raise HTTPException(
            401,
            "Unauthorized",
        )

    # Access and refresh tokens are signed with the same secret/algorithm
    # (see common.security.jwt), so a refresh token is otherwise
    # structurally indistinguishable from an access token. Reject it here
    # so a leaked/logged refresh token can't be replayed as a bearer
    # credential against any authenticated endpoint.
    if payload.get("type") == "refresh":

        raise HTTPException(
            401,
            "Unauthorized",
        )

    return payload