from fastapi import Depends, HTTPException
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from common.security.dependencies import get_current_user
from common.security.roles import Role
from common.security.status import MembershipStatus
from database.dependencies import get_db
from modules.auth.membership_model import Membership


# Used ONLY as the login-time fallback default (see
# resolve_login_organization_id) when a user has no last_organization_id
# preference (or it's no longer valid) — never re-derived per request.
# Per-request tenant resolution instead reads the organization_id already
# pinned into the access token at login/switch time (get_current_tenant,
# below). See docs/INCIDENT_REPORT_2026-07-02.md for why per-request
# re-derivation via this ranking was dangerous.
_ROLE_RANK = case(
    (Membership.role == Role.OWNER, 0),
    (Membership.role == Role.ADMIN, 1),
    (Membership.role == Role.AGENT, 2),
    (Membership.role == Role.MEMBER, 3),
    else_=99,
)

_STATUS_RANK = case(
    (Membership.status == MembershipStatus.ACTIVE, 0),
    else_=1,
)


def _ranked_membership_query(user_id):
    return (
        select(Membership)
        .where(Membership.user_id == user_id)
        .order_by(_STATUS_RANK, _ROLE_RANK, Membership.created_at.desc())
        .limit(1)
    )


def resolve_membership(db: Session, user_id):
    """Return the user's highest-ranked ``Membership`` row, or ``None``.

    Used only as the login-time fallback default and by ``/auth/me`` when
    rendering for a user with zero memberships. Returns ``None`` instead
    of raising so those callers can render gracefully.
    """
    return db.execute(_ranked_membership_query(user_id)).scalars().first()


def get_active_membership(db: Session, user_id, organization_id):
    """Return the user's membership in one SPECIFIC org, or ``None``.

    A plain, unambiguous lookup by ``(user_id, organization_id)`` — no
    ranking, no ties. This is what per-request tenant resolution uses
    once the org has already been decided (at login or switch time),
    and what validates a requested org switch.
    """
    stmt = select(Membership).where(
        Membership.user_id == user_id,
        Membership.organization_id == organization_id,
    )
    return db.execute(stmt).scalars().first()


def resolve_login_organization_id(db: Session, user) -> str:
    """Decide which org to pin a brand-new login session to.

    Prefers the user's last EXPLICIT selection (``last_organization_id``)
    if they still have an active membership there. Otherwise falls back
    to the ranking heuristic — now consulted only once, at login, as a
    default rather than re-run on every request. A fallback pick is
    never written back to ``last_organization_id``; only an explicit
    ``POST /auth/select-organization`` does that, so a one-off fallback
    guess can never silently masquerade as a real choice.
    """
    if user.last_organization_id is not None:
        membership = get_active_membership(
            db, user.id, user.last_organization_id
        )
        if membership is not None and membership.status == MembershipStatus.ACTIVE:
            return str(user.last_organization_id)

    membership = resolve_membership(db, user.id)
    if membership is None:
        raise HTTPException(403, "No organization membership found")
    return str(membership.organization_id)


def _membership_to_tenant_dict(user_id, membership) -> dict:
    return {
        "user_id": user_id,
        "organization_id": str(membership.organization_id),
        "membership_id": str(membership.id),
        "role": membership.role.value
        if hasattr(membership.role, "value")
        else str(membership.role),
        "status": membership.status.value
        if hasattr(membership.status, "value")
        else str(membership.status),
    }


def resolve_tenant_from_claims(db: Session, payload: dict) -> dict:
    """Build the tenant dict from an already-decoded JWT payload.

    Shared by the standard ``get_current_tenant`` dependency and
    telephony's hand-rolled internal-or-tenant auth path
    (``modules.telephony.router.get_initiate_principal``), so there is
    exactly one implementation of "claims -> tenant dict" rather than
    two independent copies drifting apart.
    """
    user_id = payload.get("sub")
    organization_id = payload.get("organization_id")
    if not user_id or not organization_id:
        raise HTTPException(403, "Tenant not found")

    membership = get_active_membership(db, user_id, organization_id)
    if membership is None:
        # Either a stale/tampered token, or the membership behind this
        # token's org claim was removed since the token was issued (e.g.
        # the user was kicked from that org).
        raise HTTPException(403, "Tenant not found")

    return _membership_to_tenant_dict(user_id, membership)


async def get_current_tenant(
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Resolve the caller's tenant context from the access token's
    ``organization_id`` claim — no ranking, no per-request ambiguity.
    The org was decided once, explicitly, at login or switch time (see
    ``AuthService.login`` / ``AuthService.select_organization``).
    """
    return resolve_tenant_from_claims(db, user)