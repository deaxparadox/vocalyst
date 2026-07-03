import uuid
from datetime import datetime
from typing import Optional
from sqlalchemy import ForeignKey
from sqlalchemy import String
from sqlalchemy import DateTime

from sqlalchemy.orm import (
    Mapped,
    mapped_column,
)

from database.base import BaseModel


class Session(BaseModel):

    __tablename__ = "sessions"

    user_id: Mapped[
        uuid.UUID
    ] = mapped_column(
        ForeignKey(
            "users.id"
        )
    )

    # The organization this specific login session is pinned to (see
    # docs/INCIDENT_REPORT_2026-07-02.md). Nullable only because rows
    # created before this column existed don't retroactively know their
    # org — those are force-revoked at rollout rather than backfilled.
    organization_id: Mapped[
        Optional[uuid.UUID]
    ] = mapped_column(
        ForeignKey(
            "organizations.id"
        ),
        nullable=True,
    )

    refresh_token: Mapped[
        str
    ] = mapped_column(
        String(500),
        unique=True,
    )

    expires_at: Mapped[
        datetime
    ] = mapped_column(
        DateTime
    )

    revoked: Mapped[
        bool
    ] = mapped_column(
        default=False
    )