"""Unit tests for campaign activation org-email validation."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from modules.campaign.model import Campaign
from modules.campaign.service import CampaignService
from modules.campaign.workflow_model import Workflow
from modules.organization_email.model import STATUS_VERIFIED, OrganizationEmailSettings


def _campaign() -> Campaign:
    return Campaign(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        name="Test",
        status="draft",
    )


def _workflow_with_email() -> Workflow:
    return Workflow(
        id=uuid.uuid4(),
        campaign_id=uuid.uuid4(),
        state="draft",
        nodes=[{"id": "email_1", "type": "EMAIL", "config": {}}],
        edges=[],
    )


def test_activate_allows_workflow_without_email_nodes():
    db = MagicMock()
    campaign = _campaign()
    workflow = Workflow(
        id=uuid.uuid4(),
        campaign_id=campaign.id,
        state="draft",
        nodes=[{"id": "call_1", "type": "CALL"}],
        edges=[],
    )

    with (
        patch(
            "modules.campaign.service.WorkflowRepository.get_latest_for_campaign",
            return_value=workflow,
        ),
        patch(
            "modules.campaign.service.WorkflowService.get_active_workflow",
            return_value=None,
        ),
        patch(
            "modules.campaign.service.is_within_business_hours",
            return_value=True,
        ),
        patch(
            "modules.campaign.service.WorkflowService.create_workflow"
        ) as create_mock,
    ):
        wf = Workflow(id=uuid.uuid4(), campaign_id=campaign.id, state="active")
        create_mock.return_value = wf
        result = CampaignService.activate(db, campaign)

    assert "workflow_id" in result


def test_activate_blocks_email_workflow_when_sender_missing():
    db = MagicMock()
    campaign = _campaign()

    with (
        patch(
            "modules.campaign.service.WorkflowRepository.get_latest_for_campaign",
            return_value=_workflow_with_email(),
        ),
        patch(
            "modules.organization_email.service.OrganizationEmailRepository.get_for_org",
            return_value=None,
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            CampaignService.activate(db, campaign)

    assert exc.value.status_code == 400
    assert "not configured" in str(exc.value.detail)


def test_activate_blocks_email_workflow_when_sender_not_verified():
    db = MagicMock()
    campaign = _campaign()
    row = OrganizationEmailSettings(
        id=uuid.uuid4(),
        organization_id=campaign.organization_id,
        sender_name="Acme",
        sender_email="info@acme.com",
        verification_status="pending",
    )

    with (
        patch(
            "modules.campaign.service.WorkflowRepository.get_latest_for_campaign",
            return_value=_workflow_with_email(),
        ),
        patch(
            "modules.organization_email.service.OrganizationEmailRepository.get_for_org",
            return_value=row,
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            CampaignService.activate(db, campaign)

    assert exc.value.status_code == 400
    assert "pending" in str(exc.value.detail).lower()


def test_activate_allows_email_workflow_when_sender_verified():
    db = MagicMock()
    campaign = _campaign()
    row = OrganizationEmailSettings(
        id=uuid.uuid4(),
        organization_id=campaign.organization_id,
        sender_name="Acme",
        sender_email="info@acme.com",
        verification_status=STATUS_VERIFIED,
    )

    with (
        patch(
            "modules.campaign.service.WorkflowRepository.get_latest_for_campaign",
            return_value=_workflow_with_email(),
        ),
        patch(
            "modules.organization_email.service.OrganizationEmailRepository.get_for_org",
            return_value=row,
        ),
        patch(
            "modules.campaign.service.WorkflowService.get_active_workflow",
            return_value=None,
        ),
        patch(
            "modules.campaign.service.is_within_business_hours",
            return_value=True,
        ),
        patch(
            "modules.campaign.service.WorkflowService.create_workflow"
        ) as create_mock,
    ):
        wf = Workflow(id=uuid.uuid4(), campaign_id=campaign.id, state="active")
        create_mock.return_value = wf
        result = CampaignService.activate(db, campaign)

    assert "workflow_id" in result
