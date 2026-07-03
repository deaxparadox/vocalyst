import secrets
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from modules.auth.model import User
from modules.auth.membership_model import Membership
from modules.auth.organization_model import Organization
from modules.auth.session_model import Session as UserSession
from modules.auth.audit_model import AuditLog

from modules.auth.repository import AuthRepository
from modules.auth.tenant import get_active_membership, resolve_login_organization_id

from common.security.roles import Role
from common.security.status import MembershipStatus
from common.security.password import (
    hash_password,
    verify_password,
)

from common.security.jwt import (
    create_token,
    create_refresh_token,
    decode_token,
)

from config.settings import settings
from modules.organization_email.service import OrganizationEmailService


class AuthService:

    @staticmethod
    def build_password_reset_url(token: str) -> str:
        """Build the frontend reset-password link for a given token.

        Shared by the self-service "forgot password" flow and the
        admin-triggered "reset a member's password" flow so both land on
        the same page and neither duplicates the URL-shaping logic.
        """
        base = settings.APP_LOGIN_URL
        if base.endswith("/login"):
            base = base[: -len("/login")]
        base = base.rstrip("/")
        return f"{base}/reset-password?token={token}"

    @staticmethod
    def log_event(
        db,
        user_id,
        action,
        details,
    ):

        AuthRepository.create_audit(
            db,
            AuditLog(
                user_id=user_id,
                action=action,
                details=details,
            ),
        )

    @staticmethod
    def register(
        db: Session,
        data,
    ):
        email = data.email.strip().lower()

        # Precheck so we can return a clean 409 instead of letting the
        # uniqueness constraint raise IntegrityError -> 500.
        existing = AuthRepository.get_user(db, email)
        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail="email already registered",
            )

        try:
            org = AuthRepository.create_organization(
                db,
                data.organization,
            )

            user = User(
                full_name=data.full_name,
                email=email,
                password_hash=hash_password(data.password),
            )

            user = AuthRepository.create_user(db, user)

            membership = Membership(
                user_id=user.id,
                organization_id=org.id,
                role=Role.OWNER,
                status=MembershipStatus.ACTIVE,
            )

            AuthRepository.create_membership(db, membership)

            AuthService.log_event(
                db,
                user.id,
                "REGISTER",
                user.email,
            )

            db.commit()
        except IntegrityError:
            # Race condition: someone snuck in between the precheck and
            # the insert. Bubble up as 409 instead of 500.
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail="email already registered",
            )

        return {
            "message": "registered",
            "user_id": str(user.id),
            "organization_id": str(org.id),
        }

    @staticmethod
    def login(
        db: Session,
        data,
    ):
        # Always do bcrypt work whether the user exists or not so the
        # response time doesn't leak email enumeration.
        user = AuthRepository.get_user(
            db,
            data.email.strip().lower(),
        )

        if user is None:
            # Burn comparable CPU against a dummy hash to keep timing
            # consistent with the wrong-password branch.
            verify_password(data.password, _DUMMY_BCRYPT_HASH)
            raise HTTPException(401, "invalid credentials")

        valid = verify_password(data.password, user.password_hash)
        if not valid:
            raise HTTPException(401, "invalid credentials")

        # Decide which org this session is pinned to ONCE, here — never
        # re-derived per request. See docs/INCIDENT_REPORT_2026-07-02.md.
        organization_id = resolve_login_organization_id(db, user)

        access = create_token(str(user.id), organization_id)
        refresh = create_refresh_token(str(user.id))

        AuthRepository.create_session(
            db,
            UserSession(
                user_id=user.id,
                organization_id=organization_id,
                refresh_token=refresh,
                expires_at=(
                    datetime.utcnow() + timedelta(days=30)
                ),
            ),
        )

        AuthService.log_event(db, user.id, "LOGIN", user.email)

        # Only auto-activate dormant PENDING memberships on a user's
        # genuine first-ever authentication (a brand-new invite finishing
        # signup). On every later login, leave other orgs' PENDING
        # memberships alone — silently reawakening them here is what
        # caused the 2026-07-02 incident (see docs/INCIDENT_REPORT_2026-07-02.md).
        if user.last_login_at is None:
            AuthRepository.activate_pending_memberships(db, user.id)
        user.last_login_at = datetime.utcnow()

        db.commit()

        return {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "bearer",
        }

    @staticmethod
    def refresh(
        db: Session,
        data,
    ):
        session = AuthRepository.get_session(db, data.refresh_token)

        if session is None:
            raise HTTPException(401, "invalid session")

        if session.revoked:
            raise HTTPException(401, "session revoked")

        payload = decode_token(data.refresh_token)
        if not payload:
            raise HTTPException(401, "session expired")

        if not session.organization_id:
            # Session predates org-pinning — force re-login rather than
            # mint a token with no org claim (see the Stage 4 rollout
            # step in docs/INCIDENT_REPORT_2026-07-02.md, which revokes
            # these instead of backfilling them).
            raise HTTPException(401, "session expired")

        # Source the org from the SESSION row, not the refresh token
        # itself — the refresh JWT only ever carries `sub` + `type`.
        access = create_token(payload["sub"], str(session.organization_id))

        AuthService.log_event(
            db,
            payload["sub"],
            "REFRESH",
            "token refreshed",
        )

        db.commit()

        return {
            "access_token": access,
            "token_type": "bearer",
        }

    @staticmethod
    def select_organization(db: Session, user_id: str, data) -> dict:
        """Switch the caller's pinned org for a NEW session, without
        re-entering their password.

        This is the only supported way to move between orgs — a
        deliberate, explicit, audited action, replacing the invisible
        per-request re-derivation that caused the 2026-07-02 incident.
        Requires the caller's current refresh token so we know exactly
        which session to rotate.
        """
        session = AuthRepository.get_session(db, data.refresh_token)
        if session is None or str(session.user_id) != user_id:
            raise HTTPException(401, "invalid session")
        if session.revoked:
            raise HTTPException(401, "session revoked")

        membership = get_active_membership(db, user_id, data.organization_id)
        if membership is None or membership.status != MembershipStatus.ACTIVE:
            raise HTTPException(
                403, "You are not an active member of that organization"
            )

        session.revoked = True

        access = create_token(user_id, data.organization_id)
        refresh = create_refresh_token(user_id)

        AuthRepository.create_session(
            db,
            UserSession(
                user_id=user_id,
                organization_id=data.organization_id,
                refresh_token=refresh,
                expires_at=(datetime.utcnow() + timedelta(days=30)),
            ),
        )

        user = AuthRepository.get_user_by_id(db, user_id)
        user.last_organization_id = data.organization_id

        AuthService.log_event(db, user_id, "ORG_SWITCHED", data.organization_id)
        db.commit()

        return {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "bearer",
        }

    @staticmethod
    def list_organizations(db: Session, user_id: str) -> list[dict]:
        """List every org the caller has an ACTIVE membership in.

        Powers the frontend org switcher — a user only sees a switcher
        at all when this returns more than one org.
        """
        stmt = (
            select(Membership, Organization)
            .join(Organization, Organization.id == Membership.organization_id)
            .where(
                Membership.user_id == user_id,
                Membership.status == MembershipStatus.ACTIVE,
            )
            .order_by(Organization.name.asc())
        )
        rows = db.execute(stmt).all()
        return [
            {
                "id": str(org.id),
                "name": org.name,
                "role": (
                    membership.role.value
                    if hasattr(membership.role, "value")
                    else str(membership.role)
                ),
            }
            for membership, org in rows
        ]

    @staticmethod
    def logout(
        db: Session,
        data,
    ):
        session = AuthRepository.revoke_session(db, data.refresh_token)

        if session is None:
            # Idempotent: returning 204-style "ok" so a double-logout
            # from the SPA doesn't surface as an error to the user.
            return {"message": "logged out"}

        AuthService.log_event(
            db,
            session.user_id,
            "LOGOUT",
            "session revoked",
        )

        db.commit()

        return {"message": "logged out"}

    @staticmethod
    def forgot_password(db: Session, data) -> dict:
        email = data.email.strip().lower()
        user = AuthRepository.get_user(db, email)

        # Always return the same response to prevent email enumeration.
        _SAFE_RESPONSE = {
            "message": "If that email is registered, a reset link has been sent."
        }

        if user is None:
            return _SAFE_RESPONSE

        token = secrets.token_urlsafe(32)
        user.reset_token = token
        user.reset_token_expires_at = datetime.utcnow() + timedelta(hours=1)
        db.commit()

        reset_url = AuthService.build_password_reset_url(token)

        html_body = f"""
        <div style="font-family:sans-serif;max-width:480px;margin:0 auto;padding:32px;background:#07070a;color:#e5e5e5;border-radius:12px">
          <h2 style="color:#ffffff;margin-bottom:8px">Reset your password</h2>
          <p style="color:#a3a3a3;font-size:14px">Hi {user.full_name},<br><br>
          Click the button below to reset your Tellaigent  password.
          This link expires in <strong>1 hour</strong>.</p>
          <a href="{reset_url}"
             style="display:inline-block;margin-top:24px;padding:12px 28px;background:#7c3aed;color:#ffffff;text-decoration:none;border-radius:8px;font-size:14px;font-weight:600">
            Reset Password
          </a>
          <p style="color:#525252;font-size:12px;margin-top:32px">
            If you didn't request a password reset, you can safely ignore this email.
            Your password will not change.
          </p>
        </div>
        """

        text_body = (
            f"Hi {user.full_name},\n\n"
            "Reset your Tellaigent  password by visiting the link below (expires in 1 hour):\n\n"
            f"{reset_url}\n\n"
            "If you didn't request this, ignore this email."
        )

        OrganizationEmailService.send_transactional_email_for_user(
            db,
            user.id,
            to=user.email,
            subject="Reset your Tellaigent  password",
            text_body=text_body,
            html_body=html_body,
        )

        AuthService.log_event(db, user.id, "FORGOT_PASSWORD", user.email)
        db.commit()

        return _SAFE_RESPONSE

    @staticmethod
    def reset_password(db: Session, data) -> dict:
        user = AuthRepository.get_user_by_reset_token(db, data.token)

        if user is None or user.reset_token_expires_at is None:
            raise HTTPException(400, "Invalid or expired reset link.")

        if datetime.utcnow() > user.reset_token_expires_at:
            raise HTTPException(400, "Reset link has expired. Please request a new one.")

        user.password_hash = hash_password(data.new_password)
        user.reset_token = None
        user.reset_token_expires_at = None

        # Revoke all active sessions so stale tokens can't be reused.
        db.execute(
            update(UserSession)
            .where(UserSession.user_id == user.id)
            .values(revoked=True)
        )

        AuthService.log_event(db, user.id, "RESET_PASSWORD", user.email)

        # Same first-authentication gate as login() — see the comment
        # there and docs/INCIDENT_REPORT_2026-07-02.md.
        if user.last_login_at is None:
            AuthRepository.activate_pending_memberships(db, user.id)
        user.last_login_at = datetime.utcnow()

        db.commit()

        return {"message": "Password reset successfully. You can now log in."}


# Pre-computed bcrypt hash of a fixed dummy password. We compare against
# this in the user-not-found branch of login() so response timing is
# indistinguishable from the wrong-password branch.
_DUMMY_BCRYPT_HASH = (
    "$2b$12$abcdefghijklmnopqrstuuVrI2HZ7Z9P6Z8a/jrCWfHQ.s3yJ4hxa"
)