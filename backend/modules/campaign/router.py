import logging
import uuid

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
)
from sqlalchemy.orm import Session

from common.security.authorization import requires
from common.security.roles import Role
from database.dependencies import get_db
from modules.auth.tenant import get_current_tenant
from modules.campaign.model import Campaign
from modules.campaign.repository import (
    CampaignRepository,
    ExecutionRepository,
    WorkflowRepository,
)
from modules.campaign.schema import (
    ActivateCampaign,
    CampaignListResponse,
    CampaignMonitorPayload,
    CampaignOut,
    CreateCampaign,
    MonitorExecution,
    SchedulerStatusOut,
    UpdateCampaign,
    WorkflowGraphResponse,
    WorkflowGraphSchema,
    WorkflowRestoreResponse,
    WorkflowTestLogEntry,
    WorkflowTestRequest,
    WorkflowTestResponse,
    WorkflowValidationResponse,
    WorkflowVersionDetail,
    WorkflowVersionListResponse,
    WorkflowVersionSummary,
)
from modules.campaign.scheduler import CampaignScheduler
from modules.email_accounts.schema import CampaignSenderUpdate
from modules.campaign.scheduler_diagnostics import scheduler_status
from modules.campaign.service import CampaignService
from modules.campaign.workflow_service import WorkflowService
from modules.campaign.voicemail import (
    VoicemailValidationError,
    store_recording,
    validate_audio_format,
    validate_audio_magic_bytes,
    validate_file_size,
    validate_voicemail_url,
)

router = APIRouter(
    prefix="/campaigns",
    tags=["campaigns"],
)

logger = logging.getLogger(__name__)


def _org_uuid(tenant: dict) -> uuid.UUID:
    return uuid.UUID(str(tenant["organization_id"]))


def _load_campaign(
    db: Session, org_id: uuid.UUID, campaign_id: uuid.UUID
) -> Campaign:
    campaign = CampaignRepository.get(db, org_id, campaign_id)
    if campaign is None:
        raise HTTPException(404, "campaign not found")
    return campaign


# ---------------------------------------------------------------------------
# Collection
# ---------------------------------------------------------------------------


@router.post("")
async def create(
    data: CreateCampaign,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    return CampaignService.create(db, tenant, data)


@router.get("", response_model=CampaignListResponse)
async def list_campaigns(
    status: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    from modules.folders.service import FolderService

    visible = FolderService.resolve_visible_folder_ids(db, tenant)
    campaigns, total = CampaignService.list(
        db,
        _org_uuid(tenant),
        status=status,
        limit=limit,
        offset=offset,
        visible_folder_ids=visible,
    )
    return CampaignListResponse(campaigns=campaigns, total=total)


# ---------------------------------------------------------------------------
# Lifecycle actions + executions
#
# These are declared *before* the dynamic ``/{campaign_id}`` routes so the
# static path segments ("activate", "execute", "executions") are matched
# first and never swallowed by the UUID path param.
# ---------------------------------------------------------------------------


@router.get("/scheduler-status", response_model=SchedulerStatusOut)
async def get_scheduler_status(
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN)),
):
    """Report Celery worker / Beat / Redis health for campaign dispatch.

    Restricted to OWNER / ADMIN — exposes infrastructure-level state
    (Redis connectivity, worker heartbeat, global execution queue depth)
    that should not be visible to AGENT or MEMBER roles.
    """
    return scheduler_status(db)


@router.post("/activate")
async def activate(
    data: ActivateCampaign,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    org_id = _org_uuid(tenant)
    campaign = CampaignRepository.get(db, org_id, data.campaign_id)
    if campaign is None:
        raise HTTPException(404, "campaign not found")
    return CampaignService.activate(db, campaign)


@router.post("/execute/{workflow_id}")
async def execute(
    workflow_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    org_id = _org_uuid(tenant)
    workflow = WorkflowRepository.get_for_org(db, org_id, workflow_id)
    if workflow is None:
        raise HTTPException(404, "workflow not found")

    return await CampaignService.execute(db, workflow)


@router.get("/executions/{id}")
async def status(
    id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    org_id = _org_uuid(tenant)
    row = ExecutionRepository.get_for_org(db, org_id, id)
    if row is None:
        raise HTTPException(404, "execution not found")
    return {
        "id": str(row.id),
        "workflow_id": str(row.workflow_id),
        "status": row.status,
        "output": row.output,
        "lead_id": str(row.lead_id) if row.lead_id else None,
        "attempt_number": row.attempt_number,
        "outcome": row.outcome,
        "retry_status": row.retry_status,
        "next_retry_at": (
            row.next_retry_at.isoformat() if row.next_retry_at else None
        ),
        "last_failure_reason": row.last_failure_reason,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


@router.get("/executions/{id}/retry-history")
async def execution_retry_history(
    id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    org_id = _org_uuid(tenant)
    row = ExecutionRepository.get_for_org(db, org_id, id)
    if row is None:
        raise HTTPException(404, "execution not found")
    return CampaignScheduler.retry_history(db, row)


@router.post("/{campaign_id}/pause")
async def pause_campaign(
    campaign_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    campaign = _load_campaign(db, _org_uuid(tenant), campaign_id)
    return CampaignService.pause(db, campaign)


@router.post("/{campaign_id}/resume")
async def resume_campaign(
    campaign_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    campaign = _load_campaign(db, _org_uuid(tenant), campaign_id)
    return CampaignService.resume(db, campaign)


@router.get("/{campaign_id}/schedule-status")
async def schedule_status(
    campaign_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    campaign = _load_campaign(db, _org_uuid(tenant), campaign_id)
    return CampaignScheduler.schedule_status(db, campaign)


@router.get("/{campaign_id}/metrics")
async def campaign_metrics(
    campaign_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    campaign = _load_campaign(db, _org_uuid(tenant), campaign_id)
    return CampaignScheduler.metrics(db, campaign)


@router.get("/{campaign_id}/retries")
async def campaign_retries(
    campaign_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    campaign = _load_campaign(db, _org_uuid(tenant), campaign_id)
    return CampaignScheduler.retries(db, campaign)


@router.get("/{campaign_id}/monitor", response_model=CampaignMonitorPayload)
async def campaign_monitor(
    campaign_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    """Single-request dashboard payload for the Execution Monitoring UI.

    Returns campaign metadata, execution metrics, all executions with lead
    details (capped at 200, newest-first), and the active workflow graph.
    Avoids N+1 queries by joining executions with leads in one statement.
    """
    import logging
    _log = logging.getLogger(__name__)

    campaign = _load_campaign(db, _org_uuid(tenant), campaign_id)

    try:
        metrics = CampaignScheduler.metrics(db, campaign)
    except Exception as exc:
        _log.exception("monitor: metrics failed for campaign %s", campaign_id)
        db.rollback()
        metrics = {
            "campaign_id": str(campaign_id),
            "status": campaign.status,
            "total_leads": 0,
            "queued_leads": 0,
            "active_calls": 0,
            "completed_calls": 0,
            "failed_calls": 0,
            "failed_executions": 0,
            "pending_leads": 0,
            "progress_percent": 0.0,
            "retry_count": 0,
            "retry_success_rate": 0.0,
            "exhausted_retries": 0,
            "average_attempts_per_call": 0.0,
            "human_answered": 0,
            "voicemail_detected": 0,
            "voicemail_dropped": 0,
            "voicemail_retry_count": 0,
            "voicemail_success_rate": 0.0,
            "_error": str(exc),
        }

    # Executions joined with leads — single query.
    executions: list[MonitorExecution] = []
    try:
        rows = ExecutionRepository.list_for_campaign_with_leads(db, campaign_id)
        for execution, lead in rows:
            lead_name: str | None = None
            lead_email: str | None = None
            lead_phone: str | None = None
            if lead is not None:
                parts = [p for p in [lead.first_name, lead.last_name] if p]
                lead_name = " ".join(parts) if parts else None
                lead_email = lead.email
                lead_phone = lead.phone
            executions.append(
                MonitorExecution(
                    id=execution.id,
                    status=execution.status,
                    lead_id=execution.lead_id,
                    lead_name=lead_name,
                    lead_email=lead_email,
                    lead_phone=lead_phone,
                    current_node_id=execution.current_node_id,
                    attempt_number=execution.attempt_number,
                    outcome=execution.outcome,
                    retry_status=execution.retry_status,
                    next_retry_at=execution.next_retry_at,
                    last_failure_reason=execution.last_failure_reason,
                    node_outputs=execution.node_outputs,
                    created_at=execution.created_at,
                    updated_at=execution.updated_at,
                )
            )
    except Exception:
        _log.exception("monitor: executions query failed for campaign %s", campaign_id)
        db.rollback()

    # Workflow graph (best-effort — 404 not raised for monitor).
    wf_nodes: list = []
    wf_edges: list = []
    try:
        wf = _load_active_workflow(db, campaign_id)
        wf_nodes = list(wf.nodes or [])
        wf_edges = list(wf.edges or [])
    except Exception:
        pass

    return CampaignMonitorPayload(
        campaign_id=campaign.id,
        campaign_name=campaign.name,
        campaign_status=campaign.status,
        campaign_created_at=campaign.created_at,
        lead_list_id=campaign.lead_list_id,
        metrics=metrics,
        executions=executions,
        workflow_nodes=wf_nodes,
        workflow_edges=wf_edges,
    )


# ---------------------------------------------------------------------------
# Voicemail recording management (AMD / Voicemail Drop)
# ---------------------------------------------------------------------------


@router.get("/{campaign_id}/voicemail")
async def get_voicemail(
    campaign_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    """Return the campaign's voicemail / AMD configuration."""

    return CampaignService.get_voicemail(db, _org_uuid(tenant), campaign_id)


@router.post("/{campaign_id}/voicemail")
async def set_voicemail(
    campaign_id: uuid.UUID,
    voicemail_enabled: bool = Form(True),
    retry_on_voicemail: bool = Form(False),
    amd_unknown_fallback: str = Form("human"),
    voicemail_message_url: str | None = Form(None),
    file: UploadFile | None = File(None),
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    """Upload or configure the campaign's voicemail-drop recording.

    Two ways to supply the recording (multipart form):

    * ``file`` — upload an audio file. Validated for format + size, stored,
      and the resulting URL becomes ``voicemail_message_url``.
    * ``voicemail_message_url`` — point at an externally hosted recording.
      Validated for shape (and accessibility when the network check is on).
    """

    org_id = _org_uuid(tenant)
    # Ensure the campaign exists + is tenant-scoped before doing any work.
    _load_campaign(db, org_id, campaign_id)

    resolved_url: str | None = None
    try:
        if file is not None and file.filename:
            fmt = validate_audio_format(
                filename=file.filename,
                content_type=file.content_type,
            )
            data = await file.read()
            validate_file_size(len(data))
            # Defence-in-depth: inspect actual file bytes to catch spoofed
            # Content-Type / extensions.  Warn but don't block when the
            # signature is unrecognised — some valid audio containers (e.g.
            # unusual ADIF AAC, older OGG variants) lack standard magic bytes.
            detected = validate_audio_magic_bytes(data)
            if detected is None and len(data) > 0:
                logger.warning(
                    "voicemail upload: unrecognised magic bytes, continuing "
                    "with extension/content-type validation only "
                    "(filename=%s, content_type=%s)",
                    file.filename,
                    file.content_type,
                )
            resolved_url = store_recording(
                campaign_id=str(campaign_id), data=data, fmt=fmt
            )
        elif voicemail_message_url:
            resolved_url = validate_voicemail_url(voicemail_message_url)
    except VoicemailValidationError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc

    return CampaignService.set_voicemail(
        db,
        org_id,
        campaign_id,
        voicemail_enabled=voicemail_enabled,
        message_url=resolved_url,
        retry_on_voicemail=retry_on_voicemail,
        amd_unknown_fallback=amd_unknown_fallback,
    )


# ---------------------------------------------------------------------------
# Workflow graph  (Phase 3A)
#
# Declared before the bare /{campaign_id} routes so the static "workflow"
# path segment is matched before the UUID catch-all.
# ---------------------------------------------------------------------------


def _load_active_workflow(db: Session, campaign_id: uuid.UUID):
    """Return the active workflow for *campaign_id*, falling back to the most
    recent workflow of any state (e.g. completed campaigns).  Raises 404 only
    when the campaign has no workflow at all."""
    wf = WorkflowRepository.get_active_for_campaign(db, campaign_id)
    if wf is None:
        wf = WorkflowRepository.get_latest_for_campaign(db, campaign_id)
    if wf is None:
        raise HTTPException(
            404,
            "no workflow for this campaign — use PUT /workflow to create one",
        )
    return wf


@router.get(
    "/{campaign_id}/workflow",
    response_model=WorkflowGraphResponse,
    summary="Get workflow graph",
)
async def get_workflow(
    campaign_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    """Return the active workflow graph for a campaign.

    Returns the ``nodes`` and ``edges`` arrays plus metadata.
    Responds 404 when the campaign has no active workflow (or the campaign
    itself does not exist / belongs to a different organisation).
    """
    try:
        campaign = _load_campaign(db, _org_uuid(tenant), campaign_id)
        wf = _load_active_workflow(db, campaign.id)
        logger.info(
            "Workflow GET: campaign_id=%s workflow_id=%s state=%s nodes=%d edges=%d",
            campaign_id, wf.id, wf.state,
            len(wf.nodes or []), len(wf.edges or []),
        )
        return WorkflowGraphResponse(
            workflow_id=wf.id,
            campaign_id=campaign.id,
            state=wf.state,
            nodes=list(wf.nodes or []),
            edges=list(wf.edges or []),
            node_count=len(wf.nodes or []),
            edge_count=len(wf.edges or []),
            is_graph=bool(wf.nodes),
            created_at=wf.created_at,
            updated_at=wf.updated_at,
        )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Workflow GET failed: campaign_id=%s", campaign_id)
        raise


@router.put(
    "/{campaign_id}/workflow",
    response_model=WorkflowGraphResponse,
    summary="Replace workflow graph",
)
async def put_workflow(
    campaign_id: uuid.UUID,
    body: WorkflowGraphSchema,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    """Create or replace the workflow graph for a campaign.

    * If an active workflow already exists its graph is **replaced** in-place.
    * If there is no active workflow a new one is created with state
      ``"active"``.

    The request is rejected (422) when the graph fails validation.

    Not permitted for campaigns in ``completed`` status — those are archived.
    """
    campaign = _load_campaign(db, _org_uuid(tenant), campaign_id)

    if campaign.status == "completed":
        raise HTTPException(
            409,
            "cannot update the workflow of a completed campaign",
        )

    nodes = body.to_nodes_list()
    edges = body.to_edges_list()

    # validate_workflow raises ValueError on the first error.
    try:
        WorkflowService.validate_workflow(nodes, edges)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    created_by = uuid.UUID(str(tenant["user_id"])) if tenant.get("user_id") else None
    wf = WorkflowRepository.get_active_for_campaign(db, campaign.id)
    if wf is not None:
        wf = WorkflowService.update_graph(
            db, wf, nodes=nodes, edges=edges, created_by=created_by
        )
    else:
        wf = WorkflowService.create_workflow(
            db,
            campaign_id=campaign.id,
            state="active",
            nodes=nodes,
            edges=edges,
            created_by=created_by,
        )
    db.commit()
    db.refresh(wf)

    return WorkflowGraphResponse(
        workflow_id=wf.id,
        campaign_id=campaign.id,
        state=wf.state,
        nodes=list(wf.nodes or []),
        edges=list(wf.edges or []),
        node_count=len(wf.nodes or []),
        edge_count=len(wf.edges or []),
        is_graph=bool(wf.nodes),
        created_at=wf.created_at,
        updated_at=wf.updated_at,
    )


@router.post(
    "/{campaign_id}/workflow/validate",
    response_model=WorkflowValidationResponse,
    summary="Validate workflow graph",
)
async def validate_workflow(
    campaign_id: uuid.UUID,
    body: WorkflowGraphSchema,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    """Validate a workflow graph without persisting it.

    Returns all errors and warnings in a single response so the frontend can
    surface the complete set of issues at once rather than one-at-a-time.
    Always returns HTTP 200 — ``valid`` in the body indicates the result.
    """
    # Confirm campaign ownership (same tenant guard, no 404 leak).
    _load_campaign(db, _org_uuid(tenant), campaign_id)

    nodes = body.to_nodes_list()
    edges = body.to_edges_list()
    errors, warnings = WorkflowService.validate_graph_detailed(nodes, edges)

    return WorkflowValidationResponse(
        valid=not errors,
        errors=errors,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Workflow test runner
# ---------------------------------------------------------------------------


@router.post(
    "/{campaign_id}/workflow/test",
    response_model=WorkflowTestResponse,
    summary="Run a test execution of the workflow",
)
async def test_workflow(
    campaign_id: uuid.UUID,
    body: WorkflowTestRequest,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    """Execute the campaign's workflow in test mode.

    * Sends a real email to ``test_email``.
    * Optionally skips WAIT node durations so the test finishes immediately.
    * Checks for email replies via IMAP (when IMAP is configured).
    * Places a real call to ``test_phone`` (or the CALL node's configured
      ``to_number``) when telephony is enabled.
    * Returns a step-by-step execution log for display in the UI.

    The test run does **not** create an ``Execution`` database row — it is a
    stateless dry-run that uses the live node handlers but bypasses the
    scheduler and retry engine.
    """
    from datetime import datetime, timezone
    from modules.campaign.workflow_service import WorkflowService
    from modules.campaign.node_handlers.email_handler import EmailNodeHandler
    from modules.campaign.node_handlers.call_handler import CallNodeHandler
    from modules.campaign.node_handlers.wait_handler import WaitNodeHandler
    from modules.campaign.node_handlers.condition_handler import ConditionNodeHandler
    from modules.campaign.node_handlers.stop_handler import StopNodeHandler
    from modules.campaign.node_handlers.linkedin_handler import LinkedInNodeHandler
    from modules.campaign.execution_model import Execution

    campaign = _load_campaign(db, _org_uuid(tenant), campaign_id)
    wf = _load_active_workflow(db, campaign.id)

    from modules.campaign.service import CampaignService, _workflow_has_email_nodes

    if _workflow_has_email_nodes(wf):
        CampaignService._validate_org_email_for_activation(
            db, campaign.organization_id, campaign
        )

    # Build a synthetic execution object (not persisted) that carries test
    # context through the node handlers.
    synthetic_execution = Execution(
        workflow_id=wf.id,
        status="running",
        context={
            "lead": {
                "email": body.test_email,
                "phone": body.test_phone or "",
                "first_name": "Test",
                "last_name": "User",
                "name": "Test User",
                "company": "Test Co",
                "job_title": "Tester",
            },
            "campaign_id": str(campaign_id),
            "organization_id": str(campaign.organization_id),
        },
        node_outputs={},
    )

    handlers = {
        "EMAIL":     EmailNodeHandler(),
        "CALL":      CallNodeHandler(),
        "WAIT":      WaitNodeHandler(),
        "CONDITION": ConditionNodeHandler(),
        "STOP":      StopNodeHandler(),
        "LINKEDIN":  LinkedInNodeHandler(),
    }

    logs: list[dict] = []
    step = 0
    result = "completed"
    error: str | None = None

    def _log(node: dict, status: str, message: str, output: dict | None = None):
        nonlocal step
        step += 1
        logs.append({
            "step": step,
            "node_id": node.get("id", ""),
            "node_type": node.get("type", ""),
            "node_label": node.get("label") or node.get("type", ""),
            "status": status,
            "message": message,
            "output": output,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    try:
        current_node = WorkflowService.get_entry_node(wf)
    except ValueError as exc:
        return WorkflowTestResponse(
            workflow_id=str(wf.id),
            test_email=body.test_email,
            test_phone=body.test_phone,
            result="failed",
            logs=[],
            error=str(exc),
        )

    visited: set[str] = set()
    MAX_STEPS = 20  # guard against graph cycles during test

    while current_node and len(visited) < MAX_STEPS:
        node_id = current_node.get("id", "")
        node_type = (current_node.get("type") or "").upper()

        if node_id in visited:
            _log(current_node, "failed", "Cycle detected — aborting test run")
            result = "failed"
            break
        visited.add(node_id)

        handler = handlers.get(node_type)
        if handler is None:
            _log(current_node, "failed", f"No handler for node type '{node_type}'")
            result = "failed"
            break

        # ── WAIT: skip duration in test mode ────────────────────────────
        if node_type == "WAIT" and body.skip_wait:
            _log(current_node, "skipped",
                 f"Wait node skipped in test mode "
                 f"(would wait {current_node.get('duration', '?')} "
                 f"{current_node.get('unit', 'minutes')})")
            node_result_output: dict = {"skipped": True, "reason": "test_mode"}
            synthetic_execution.node_outputs = {
                **(synthetic_execution.node_outputs or {}),
                node_id: node_result_output,
            }
            next_nodes = WorkflowService.get_next_nodes(wf, node_id)
            current_node = next_nodes[0] if next_nodes else None
            continue

        # ── STOP: terminal ───────────────────────────────────────────────
        if node_type == "STOP":
            _log(current_node, "completed", "Workflow stopped at STOP node")
            result = "stopped"
            break

        # ── Phone override for CALL node in test mode ────────────────────
        if node_type == "CALL" and body.test_phone:
            node_with_override = dict(current_node)
            cfg = dict(node_with_override.get("config") or {})
            if not cfg.get("to_number") and not node_with_override.get("to_number"):
                node_with_override["to_number"] = body.test_phone
            current_node = node_with_override

        _log(current_node, "running", f"Executing {node_type} node…")

        try:
            node_result = await handler.execute(db, synthetic_execution, current_node)
        except Exception as exc:
            _log(current_node, "failed", f"Node raised an exception: {exc}")
            result = "failed"
            error = str(exc)
            break

        # Store node output for downstream condition evaluation.
        if node_result.output:
            synthetic_execution.node_outputs = {
                **(synthetic_execution.node_outputs or {}),
                node_id: node_result.output,
            }

        # Determine log status from outcome.
        if node_type == "CONDITION":
            cond_result = node_result.output.get("condition_result") if node_result.output else None
            label = "condition_true" if cond_result else "condition_false"
            ctype = node_result.output.get("condition_type", "") if node_result.output else ""
            _log(current_node, label,
                 f"Condition '{ctype}' evaluated → {'TRUE' if cond_result else 'FALSE'}",
                 node_result.output)
        elif node_type == "EMAIL":
            sent = (node_result.output or {}).get("sent", False)
            from_addr = (node_result.output or {}).get("from_email")
            from_label = f" from {from_addr}" if from_addr else ""
            _log(current_node,
                 "completed" if sent else "failed",
                 (f"Email sent to {body.test_email}{from_label}" if sent
                  else f"Email failed: {(node_result.output or {}).get('error', 'unknown')}"),
                 node_result.output)
        elif node_type == "CALL":
            phone = body.test_phone or current_node.get("to_number") or "lead phone"
            _log(current_node,
                 "completed" if node_result.advance else "running",
                 (f"Call initiated to {phone}" if node_result.outcome != "failed"
                  else f"Call failed: {(node_result.output or {}).get('error', 'unknown')}"),
                 node_result.output)
        else:
            _log(current_node,
                 node_result.outcome or "completed",
                 f"{node_type} completed with outcome '{node_result.outcome}'",
                 node_result.output)

        if not node_result.advance:
            # Non-advancing node (e.g. CALL in telephony mode waiting for webhook).
            result = "completed"
            break

        # Follow next node.
        if node_result.next_node_id:
            node_map = {n["id"]: n for n in (wf.nodes or [])}
            current_node = node_map.get(node_result.next_node_id)
        else:
            next_nodes = WorkflowService.get_next_nodes(wf, node_id)
            current_node = next_nodes[0] if next_nodes else None

    return WorkflowTestResponse(
        workflow_id=str(wf.id),
        test_email=body.test_email,
        test_phone=body.test_phone,
        result=result,
        logs=[WorkflowTestLogEntry(**entry) for entry in logs],
        error=error,
    )


# ---------------------------------------------------------------------------
# Workflow version history  (Phase 3C)
# ---------------------------------------------------------------------------


@router.get(
    "/{campaign_id}/workflow/versions",
    response_model=WorkflowVersionListResponse,
    summary="List workflow version history",
)
async def list_workflow_versions(
    campaign_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    """Return the version history for the campaign's active workflow.

    Versions are ordered newest-first.  Each entry includes the version number,
    creation timestamp, and the author UUID (if recorded).  Graph payloads are
    omitted for brevity — use GET /versions/{version} to fetch a snapshot.

    Returns 404 when the campaign has no active workflow.
    """
    campaign = _load_campaign(db, _org_uuid(tenant), campaign_id)
    wf = _load_active_workflow(db, campaign.id)
    versions = WorkflowService.list_versions(db, wf.id)
    return WorkflowVersionListResponse(
        workflow_id=wf.id,
        versions=[WorkflowVersionSummary.model_validate(v) for v in versions],
        total=len(versions),
    )


@router.get(
    "/{campaign_id}/workflow/versions/{version}",
    response_model=WorkflowVersionDetail,
    summary="Get a workflow version snapshot",
)
async def get_workflow_version(
    campaign_id: uuid.UUID,
    version: int,
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    """Return the full graph snapshot (nodes + edges) for a specific version.

    Returns 404 when the campaign, workflow, or version number is not found.
    """
    campaign = _load_campaign(db, _org_uuid(tenant), campaign_id)
    wf = _load_active_workflow(db, campaign.id)
    record = WorkflowService.get_version(db, wf.id, version)
    if record is None:
        raise HTTPException(
            404,
            f"version {version} not found for this workflow",
        )
    return WorkflowVersionDetail.model_validate(record)


@router.post(
    "/{campaign_id}/workflow/versions/{version}/restore",
    response_model=WorkflowRestoreResponse,
    summary="Restore a workflow version",
)
async def restore_workflow_version(
    campaign_id: uuid.UUID,
    version: int,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    """Restore the campaign's workflow graph to the state captured in *version*.

    A **new** version record is created with the restored content so the
    operation is fully auditable and history is never destroyed.

    Not permitted for campaigns in ``completed`` status.

    Returns 404 when the campaign, workflow, or requested version is missing.
    Returns 422 when the snapshot fails graph validation.
    """
    campaign = _load_campaign(db, _org_uuid(tenant), campaign_id)

    if campaign.status == "completed":
        raise HTTPException(
            409,
            "cannot restore a workflow version for a completed campaign",
        )

    wf = _load_active_workflow(db, campaign.id)
    created_by = uuid.UUID(str(tenant["user_id"])) if tenant.get("user_id") else None

    try:
        wf, new_ver = WorkflowService.restore_version(
            db, wf, version, created_by=created_by
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    db.commit()
    db.refresh(wf)

    return WorkflowRestoreResponse(
        workflow_id=wf.id,
        restored_from_version=version,
        new_version=new_ver.version,
        nodes=list(wf.nodes or []),
        edges=list(wf.edges or []),
    )


# ---------------------------------------------------------------------------
# Single campaign (dynamic id — declared last)
# ---------------------------------------------------------------------------


@router.patch("/{campaign_id}/sender", response_model=CampaignOut)
async def set_campaign_sender(
    campaign_id: uuid.UUID,
    data: CampaignSenderUpdate,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    return CampaignService.set_sender(
        db,
        _org_uuid(tenant),
        campaign_id,
        data.email_account_id,
    )


@router.get("/{campaign_id}", response_model=CampaignOut)
async def get_campaign(
    campaign_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    return CampaignService.get_one(db, _org_uuid(tenant), campaign_id)


@router.patch("/{campaign_id}", response_model=CampaignOut)
async def update_campaign(
    campaign_id: uuid.UUID,
    data: UpdateCampaign,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    return CampaignService.update(db, _org_uuid(tenant), campaign_id, data)


@router.delete("/{campaign_id}", status_code=204)
async def delete_campaign(
    campaign_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    CampaignService.delete(db, _org_uuid(tenant), campaign_id)
