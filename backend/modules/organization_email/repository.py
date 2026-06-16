"""Org-scoped persistence for the SES sender identity."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from modules.organization_email.model import OrganizationEmailSettings


class OrganizationEmailRepository:
    @staticmethod
    def get_for_org(
        db: Session, org_id: uuid.UUID
    ) -> OrganizationEmailSettings | None:
        return (
            db.query(OrganizationEmailSettings)
            .filter_by(organization_id=org_id)
            .first()
        )

    @staticmethod
    def create(
        db: Session, org_id: uuid.UUID, **fields
    ) -> OrganizationEmailSettings:
        row = OrganizationEmailSettings(organization_id=org_id, **fields)
        db.add(row)
        db.commit()
        db.refresh(row)
        return row

    @staticmethod
    def save(db: Session, row: OrganizationEmailSettings) -> OrganizationEmailSettings:
        db.add(row)
        db.commit()
        db.refresh(row)
        return row
