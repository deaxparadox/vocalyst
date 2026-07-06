"""Org-scoped persistence for connected email accounts."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from modules.email_accounts.model import EmailAccount


class EmailAccountRepository:
    @staticmethod
    def list_for_org(db: Session, org_id: uuid.UUID) -> list[EmailAccount]:
        return (
            db.query(EmailAccount)
            .filter_by(organization_id=org_id)
            .order_by(EmailAccount.created_at.desc())
            .all()
        )

    @staticmethod
    def get_for_org(
        db: Session, org_id: uuid.UUID, account_id: uuid.UUID
    ) -> EmailAccount | None:
        return (
            db.query(EmailAccount)
            .filter_by(id=account_id, organization_id=org_id)
            .first()
        )

    @staticmethod
    def get_active_for_org(db: Session, org_id: uuid.UUID) -> EmailAccount | None:
        """Return the org's single active mailbox, or ``None``.

        Ties (more than one active row — always possible pre-mode-gating,
        since nothing enforced exclusivity before) resolve to the most
        recently updated account.
        """
        return (
            db.query(EmailAccount)
            .filter_by(organization_id=org_id, is_active=True)
            .order_by(EmailAccount.updated_at.desc())
            .first()
        )

    @staticmethod
    def upsert(
        db: Session,
        *,
        org_id: uuid.UUID,
        provider: str,
        email: str,
        access_token_enc: str,
        refresh_token_enc: str,
        token_expiry: datetime | None,
        display_name: str | None = None,
    ) -> EmailAccount:
        row = (
            db.query(EmailAccount)
            .filter_by(organization_id=org_id, provider=provider, email=email)
            .first()
        )
        if row is None:
            row = EmailAccount(
                organization_id=org_id,
                provider=provider,
                email=email,
                display_name=display_name,
                access_token_enc=access_token_enc,
                refresh_token_enc=refresh_token_enc,
                token_expiry=token_expiry,
                is_active=True,
            )
            db.add(row)
        else:
            row.access_token_enc = access_token_enc
            row.refresh_token_enc = refresh_token_enc
            row.token_expiry = token_expiry
            row.is_active = True
            if display_name:
                row.display_name = display_name
        db.commit()
        db.refresh(row)
        return row

    @staticmethod
    def delete_for_org(
        db: Session, org_id: uuid.UUID, account_id: uuid.UUID
    ) -> bool:
        row = EmailAccountRepository.get_for_org(db, org_id, account_id)
        if row is None:
            return False
        db.delete(row)
        db.commit()
        return True

    @staticmethod
    def mark_inactive(db: Session, account: EmailAccount) -> None:
        account.is_active = False
        db.commit()
