"""Unit tests for campaign activation org-email validation.

Validation is org-wide via ``EmailRoutingService`` — not per-campaign
``campaign.email_account_id`` — since at most one mailbox can ever be
active for an org in Mailbox mode, and SES uses one org-wide sender
identity.
"""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from modules.campaign.model import Campaign
from modules.campaign.service import CampaignService
from modules.campaign.workflow_model import Workflow
from modules.email_accounts.model import EmailAccount


def _campaign(email_account_id: uuid.UUID | None = None) -> Campaign:
    return Campaign(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        name="Test",
        status="draft",
        email_account_id=email_account_id,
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


def test_activate_blocks_email_workflow_when_mode_unset():
    db = MagicMock()
    campaign = _campaign()

    with (
        patch(
            "modules.campaign.service.WorkflowRepository.get_latest_for_campaign",
            return_value=_workflow_with_email(),
        ),
        patch(
            "modules.email_routing.service.EmailRoutingService.get_mode",
            return_value=None,
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            CampaignService.activate(db, campaign)

    assert exc.value.status_code == 400
    assert "sending mode" in str(exc.value.detail).lower()


def test_activate_blocks_email_workflow_ses_mode_when_sender_not_ready():
    db = MagicMock()
    campaign = _campaign()

    with (
        patch(
            "modules.campaign.service.WorkflowRepository.get_latest_for_campaign",
            return_value=_workflow_with_email(),
        ),
        patch(
            "modules.email_routing.service.EmailRoutingService.get_mode",
            return_value="ses",
        ),
        patch(
            "modules.organization_email.service.OrganizationEmailService.resolve_sender",
            side_effect=ValueError("Organization sender email is not verified."),
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            CampaignService.activate(db, campaign)

    assert exc.value.status_code == 400
    assert "not verified" in str(exc.value.detail).lower()


def test_activate_allows_email_workflow_ses_mode_when_verified():
    db = MagicMock()
    campaign = _campaign()

    with (
        patch(
            "modules.campaign.service.WorkflowRepository.get_latest_for_campaign",
            return_value=_workflow_with_email(),
        ),
        patch(
            "modules.email_routing.service.EmailRoutingService.get_mode",
            return_value="ses",
        ),
        patch(
            "modules.organization_email.service.OrganizationEmailService.resolve_sender"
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


def test_activate_blocks_email_workflow_mailbox_mode_when_no_active_mailbox():
    db = MagicMock()
    campaign = _campaign(email_account_id=uuid.uuid4())

    with (
        patch(
            "modules.campaign.service.WorkflowRepository.get_latest_for_campaign",
            return_value=_workflow_with_email(),
        ),
        patch(
            "modules.email_routing.service.EmailRoutingService.get_mode",
            return_value="mailbox",
        ),
        patch(
            "modules.email_accounts.service.EmailAccountService.get_active_account",
            return_value=None,
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            CampaignService.activate(db, campaign)

    assert exc.value.status_code == 400
    assert "connect" in str(exc.value.detail).lower()


def test_activate_allows_email_workflow_mailbox_mode_when_active_mailbox_exists():
    """The org's active mailbox is what's checked — not campaign.email_account_id,
    which is preserved but no longer authoritative."""
    db = MagicMock()
    campaign = _campaign(email_account_id=None)
    account = EmailAccount(
        id=uuid.uuid4(),
        organization_id=campaign.organization_id,
        provider="gmail",
        email="sales@acme.com",
        access_token_enc="enc",
        refresh_token_enc="enc",
        is_active=True,
    )

    with (
        patch(
            "modules.campaign.service.WorkflowRepository.get_latest_for_campaign",
            return_value=_workflow_with_email(),
        ),
        patch(
            "modules.email_routing.service.EmailRoutingService.get_mode",
            return_value="mailbox",
        ),
        patch(
            "modules.email_accounts.service.EmailAccountService.get_active_account",
            return_value=account,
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
