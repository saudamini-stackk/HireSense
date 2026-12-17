from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.datetime_utils import to_utc_iso
from app.core.security import get_current_user
from app.db.database import get_db
from app.models.candidate import Candidate
from app.models.fairness import (
    AuditDimensionConfig,
    AuditScheduleConfig,
    FairnessAuditRun,
    FairnessInvestigation,
)
from app.models.user import User
from app.schemas.fairness import (
    AuditDimensionCreate,
    CandidateAuditAttributesUpdate,
    InvestigationUpdateRequest,
    RunAuditRequest,
    ScheduleUpdateRequest,
)
from app.services.audit_service import record_audit_event
from app.services.fairness_service import (
    run_fairness_audit,
    update_candidate_audit_attributes,
    update_investigation,
)
from app.services.scheduler_service import (
    compute_next_run,
    ensure_schedule_config,
    execute_scheduled_audit_cycle,
)

router = APIRouter(prefix="/api/fairness", tags=["fairness"])


def _serialize_audit_run(run: FairnessAuditRun) -> dict:
    return {
        "id": run.id,
        "audit_code": run.audit_code,
        "job_id": run.job_id,
        "job_code": run.job_code,
        "job_title": run.job_title,
        "criteria_version": run.criteria_version,
        "dimension": run.dimension,
        "dimension_label": run.dimension_label,
        "date_from": to_utc_iso(run.date_from),
        "date_to": to_utc_iso(run.date_to),
        "trigger_type": run.trigger_type,
        "triggered_by": run.triggered_by,
        "overall_outcome": run.overall_outcome,
        "groups_evaluated": run.groups_evaluated,
        "applications_included": run.applications_included,
        "applications_excluded": run.applications_excluded,
        "exclusion_breakdown": run.exclusion_breakdown or {},
        "lowest_parity_ratio": run.lowest_parity_ratio,
        "lowest_parity_pct": (
            round(run.lowest_parity_ratio * 100, 1)
            if run.lowest_parity_ratio is not None
            else None
        ),
        "breaches_detected": run.breaches_detected,
        "mixed_criteria_versions": run.mixed_criteria_versions,
        "small_sample_warning": run.small_sample_warning,
        "group_results": run.group_results or [],
        "denominator_policy": run.denominator_policy,
        "notes": run.notes,
        "created_at": to_utc_iso(run.created_at),
    }


def _serialize_investigation(inv: FairnessInvestigation) -> dict:
    return {
        "id": inv.id,
        "investigation_code": inv.investigation_code,
        "audit_run_id": inv.audit_run_id,
        "job_id": inv.job_id,
        "job_code": inv.job_code,
        "job_title": inv.job_title,
        "dimension": inv.dimension,
        "affected_group": inv.affected_group,
        "detected_parity_ratio": inv.detected_parity_ratio,
        "detected_parity_pct": round(inv.detected_parity_ratio * 100, 1),
        "status": inv.status,
        "assigned_reviewer": inv.assigned_reviewer,
        "suspected_cause": inv.suspected_cause,
        "investigation_notes": inv.investigation_notes,
        "corrective_action": inv.corrective_action,
        "follow_up_audit_id": inv.follow_up_audit_id,
        "resolution_history": inv.resolution_history or [],
        "created_at": to_utc_iso(inv.created_at),
        "updated_at": to_utc_iso(inv.updated_at),
        "resolved_at": to_utc_iso(inv.resolved_at),
    }


def _serialize_schedule(cfg: AuditScheduleConfig) -> dict:
    return {
        "enabled": cfg.enabled,
        "frequency": cfg.frequency,
        "dimension": cfg.dimension,
        "last_run_at": to_utc_iso(cfg.last_run_at),
        "next_run_at": to_utc_iso(cfg.next_run_at),
        "last_run_status": cfg.last_run_status,
        "last_error": cfg.last_error,
        "updated_by": cfg.updated_by,
        "updated_at": to_utc_iso(cfg.updated_at),
        "offline_limitation": (
            "Scheduled audits execute via an in-process FastAPI background loop while the backend "
            "server is online. If the server is stopped across a scheduled window, the pending cycle "
            "runs automatically after the backend restarts."
        ),
    }


@router.get("/overview")
def get_fairness_overview(
    job_id: int | None = Query(default=None),
    dimension: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Fetch latest audit runs, dimensions, open investigations, and schedule status."""
    dimensions = (
        db.query(AuditDimensionConfig)
        .filter(AuditDimensionConfig.is_active.is_(True))
        .order_by(AuditDimensionConfig.id.asc())
        .all()
    )
    runs_query = db.query(FairnessAuditRun)
    if job_id is not None:
        runs_query = runs_query.filter(FairnessAuditRun.job_id == job_id)
    if dimension:
        runs_query = runs_query.filter(FairnessAuditRun.dimension == dimension)

    runs = (
        runs_query.order_by(FairnessAuditRun.created_at.desc(), FairnessAuditRun.id.desc())
        .limit(50)
        .all()
    )

    investigations = (
        db.query(FairnessInvestigation)
        .order_by(FairnessInvestigation.created_at.desc(), FairnessInvestigation.id.desc())
        .all()
    )
    schedule_cfg = ensure_schedule_config(db)

    return {
        "latest_run": _serialize_audit_run(runs[0]) if runs else None,
        "runs": [_serialize_audit_run(r) for r in runs],
        "dimensions": [
            {
                "id": d.id,
                "key": d.key,
                "label": d.label,
                "allowed_groups": d.allowed_groups or [],
                "description": d.description,
            }
            for d in dimensions
        ],
        "investigations": [_serialize_investigation(inv) for inv in investigations],
        "open_investigations_count": sum(
            1 for inv in investigations if inv.status in ("Open", "Under Investigation")
        ),
        "schedule": _serialize_schedule(schedule_cfg),
    }


@router.post("/audits/run", status_code=status.HTTP_201_CREATED)
def trigger_fairness_audit(
    payload: RunAuditRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Run a live database-connected fairness audit for a comparable job cohort."""
    run = run_fairness_audit(
        db,
        job_id=payload.job_id,
        dimension=payload.dimension,
        criteria_version=payload.criteria_version,
        date_from=payload.date_from,
        date_to=payload.date_to,
        trigger_type="manual",
        triggered_by=current_user.full_name,
        notes=payload.notes,
    )
    return _serialize_audit_run(run)


@router.get("/audits")
def list_audit_runs(
    job_id: int | None = Query(default=None),
    dimension: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """List immutable historical fairness audit snapshots."""
    query = db.query(FairnessAuditRun)
    if job_id is not None:
        query = query.filter(FairnessAuditRun.job_id == job_id)
    if dimension:
        query = query.filter(FairnessAuditRun.dimension == dimension)
    runs = query.order_by(FairnessAuditRun.created_at.desc(), FairnessAuditRun.id.desc()).all()
    return {"runs": [_serialize_audit_run(r) for r in runs]}


@router.get("/investigations")
def list_investigations(
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = db.query(FairnessInvestigation)
    if status_filter and status_filter != "all":
        query = query.filter(FairnessInvestigation.status == status_filter)
    items = query.order_by(FairnessInvestigation.created_at.desc()).all()
    return {"investigations": [_serialize_investigation(inv) for inv in items]}


@router.patch("/investigations/{investigation_id}")
def patch_investigation(
    investigation_id: int,
    payload: InvestigationUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update investigation notes, corrective actions, or resolve after a follow-up audit."""
    inv = update_investigation(
        db,
        investigation_id=investigation_id,
        new_status=payload.status,
        assigned_reviewer=payload.assigned_reviewer,
        suspected_cause=payload.suspected_cause,
        investigation_notes=payload.investigation_notes,
        corrective_action=payload.corrective_action,
        follow_up_audit_id=payload.follow_up_audit_id,
        actor_name=current_user.full_name,
    )
    return _serialize_investigation(inv)


@router.get("/dimensions")
def list_dimensions(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    dims = db.query(AuditDimensionConfig).filter(AuditDimensionConfig.is_active.is_(True)).all()
    return {
        "dimensions": [
            {
                "id": d.id,
                "key": d.key,
                "label": d.label,
                "allowed_groups": d.allowed_groups or [],
                "description": d.description,
            }
            for d in dims
        ]
    }


@router.post("/dimensions", status_code=status.HTTP_201_CREATED)
def create_dimension(
    payload: AuditDimensionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    existing = (
        db.query(AuditDimensionConfig)
        .filter(AuditDimensionConfig.key == payload.key)
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Audit dimension '{payload.key}' already exists.",
        )

    dim = AuditDimensionConfig(
        key=payload.key,
        label=payload.label.strip(),
        allowed_groups=payload.allowed_groups,
        description=payload.description.strip(),
        is_active=True,
    )
    db.add(dim)
    record_audit_event(
        db,
        event_type="audit_dimension_created",
        actor=current_user.full_name,
        description=(
            f"Configured synthetic audit dimension '{dim.label}' ({dim.key}) with groups: "
            f"{', '.join(dim.allowed_groups)}."
        ),
    )
    db.commit()
    db.refresh(dim)
    return {
        "id": dim.id,
        "key": dim.key,
        "label": dim.label,
        "allowed_groups": dim.allowed_groups,
        "description": dim.description,
    }


@router.get("/candidates-metadata")
def list_candidate_audit_metadata(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """List candidates with their declared synthetic audit metadata for recruiter management."""
    candidates = db.query(Candidate).order_by(Candidate.candidate_code.asc()).all()
    return {
        "candidates": [
            {
                "id": c.id,
                "candidate_code": c.candidate_code,
                "full_name": c.full_name,
                "audit_attributes": c.audit_attributes or {},
            }
            for c in candidates
        ]
    }


@router.patch("/candidates/{candidate_id}/audit-attributes")
def patch_candidate_audit_attributes(
    candidate_id: int,
    payload: CandidateAuditAttributesUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update explicitly declared synthetic audit-group metadata for a candidate."""
    cand = update_candidate_audit_attributes(
        db,
        candidate_id=candidate_id,
        attributes=payload.attributes,
        actor_name=current_user.full_name,
    )
    return {
        "id": cand.id,
        "candidate_code": cand.candidate_code,
        "full_name": cand.full_name,
        "audit_attributes": cand.audit_attributes or {},
    }


@router.get("/schedule")
def get_schedule(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return _serialize_schedule(ensure_schedule_config(db))


@router.put("/schedule")
def update_schedule(
    payload: ScheduleUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    dim = (
        db.query(AuditDimensionConfig)
        .filter(AuditDimensionConfig.key == payload.dimension, AuditDimensionConfig.is_active.is_(True))
        .first()
    )
    if dim is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown audit dimension '{payload.dimension}'.",
        )

    cfg = ensure_schedule_config(db)
    now = datetime.now(timezone.utc)
    cfg.enabled = payload.enabled
    cfg.frequency = payload.frequency
    cfg.dimension = payload.dimension
    cfg.next_run_at = compute_next_run(now, payload.frequency) if payload.enabled else None
    cfg.updated_by = current_user.full_name
    cfg.updated_at = now

    record_audit_event(
        db,
        event_type="audit_schedule_updated",
        actor=current_user.full_name,
        description=(
            f"Updated scheduled fairness audit: enabled={cfg.enabled}, "
            f"frequency={cfg.frequency}, dimension={cfg.dimension}."
        ),
    )
    db.commit()
    db.refresh(cfg)
    return _serialize_schedule(cfg)


@router.post("/schedule/run-now")
def run_scheduled_now(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Manually trigger the scheduled maintenance audit cycle (respecting duplicate guard)."""
    result = execute_scheduled_audit_cycle(db, triggered_by=f"{current_user.full_name} (Scheduled)")
    return {
        "result": result,
        "schedule": _serialize_schedule(ensure_schedule_config(db)),
    }
