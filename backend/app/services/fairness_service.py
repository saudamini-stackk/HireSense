"""Fairness audit engine and breach investigation service for HireSense.

Computes group-wise selection rates and 80% parity ratios within comparable job cohorts
using explicitly declared synthetic audit metadata stored separately from screening logic.
Creates persistent investigation records when parity falls below 0.80 and enforces
evidence-based resolution rules.
"""

from datetime import datetime, timezone
from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.core.datetime_utils import ensure_utc, to_sqlite_utc
from app.models.candidate import Application, Candidate
from app.models.fairness import (
    AuditDimensionConfig,
    FairnessAuditRun,
    FairnessInvestigation,
)
from app.models.intake import IntakeStagedResume
from app.models.job import Job
from app.services.audit_service import record_audit_event

FAIRNESS_THRESHOLD = 0.80
MIN_RELIABLE_GROUP_SAMPLE = 5
COMPLETED_OUTCOMES = {"Shortlisted", "Waitlisted", "Rejected"}

DENOMINATOR_POLICY = (
    "Completed-screening denominator includes each application's latest outcome among "
    "Shortlisted, Waitlisted, and Rejected within the selected job, criteria version, and "
    "date window. Historical rescreening events are not double-counted. Pending Manual Review "
    "applications, pending Role Assignments, and undeclared audit-group applications are "
    "excluded from parity division and reported separately."
)


def _next_audit_code(db: Session) -> str:
    max_id = db.query(func.max(FairnessAuditRun.id)).scalar() or 0
    num = max_id + 1
    while db.query(FairnessAuditRun.id).filter(FairnessAuditRun.audit_code == f"AUD-{num:04d}").first():
        num += 1
    return f"AUD-{num:04d}"


def _next_investigation_code(db: Session) -> str:
    max_id = db.query(func.max(FairnessInvestigation.id)).scalar() or 0
    num = max_id + 1
    while (
        db.query(FairnessInvestigation.id)
        .filter(FairnessInvestigation.investigation_code == f"INV-{num:04d}")
        .first()
    ):
        num += 1
    return f"INV-{num:04d}"


def run_fairness_audit(
    db: Session,
    *,
    job_id: int,
    dimension: str = "university_tier",
    criteria_version: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    trigger_type: str = "manual",
    triggered_by: str = "Recruiter",
    notes: str = "",
) -> FairnessAuditRun:
    """
    Execute an immutable fairness audit for one comparable job cohort.
    Never uses audit-group metadata to modify screening scores or rankings.
    Uses full float precision for pass/breach (>= 0.80) comparisons.
    """
    job = db.query(Job).filter(Job.id == job_id).first()
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job opening {job_id} was not found.",
        )

    dim_cfg = (
        db.query(AuditDimensionConfig)
        .filter(AuditDimensionConfig.key == dimension, AuditDimensionConfig.is_active.is_(True))
        .first()
    )
    if dim_cfg is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Audit dimension '{dimension}' is not configured or inactive.",
        )

    query = (
        db.query(Application)
        .options(joinedload(Application.candidate))
        .filter(Application.job_id == job.id)
    )
    if criteria_version is not None:
        query = query.filter(Application.current_criteria_version == criteria_version)
    if date_from is not None:
        query = query.filter(Application.applied_at >= to_sqlite_utc(date_from))
    if date_to is not None:
        query = query.filter(Application.applied_at <= to_sqlite_utc(date_to))

    apps = query.all()

    pending_role_count = (
        db.query(IntakeStagedResume.id)
        .filter(
            IntakeStagedResume.resolution_state == "pending",
            (IntakeStagedResume.assigned_job_id == job.id)
            | (IntakeStagedResume.suggested_job_id == job.id),
        )
        .count()
    )

    completed_apps: list[Application] = []
    manual_review_excluded = 0

    for app in apps:
        if app.current_status in COMPLETED_OUTCOMES:
            completed_apps.append(app)
        else:
            manual_review_excluded += 1

    distinct_versions = {
        a.current_criteria_version
        for a in completed_apps
        if a.current_criteria_version is not None
    }
    mixed_criteria_versions = criteria_version is None and len(distinct_versions) > 1

    # Bucket completed applications by declared synthetic audit attribute
    buckets: dict[str, list[Application]] = {}
    undeclared_apps: list[Application] = []

    for app in completed_apps:
        attrs = (app.candidate.audit_attributes or {}) if app.candidate else {}
        raw_val = attrs.get(dimension)
        group_name = raw_val.strip() if isinstance(raw_val, str) and raw_val.strip() else None
        if group_name is None:
            undeclared_apps.append(app)
        else:
            buckets.setdefault(group_name, []).append(app)

    # Preserve configured group order, plus any extra declared group labels
    ordered_groups = list(dim_cfg.allowed_groups or [])
    for extra in sorted(buckets.keys()):
        if extra not in ordered_groups:
            ordered_groups.append(extra)

    declared_stats: list[dict] = []
    for gname in ordered_groups:
        g_apps = buckets.get(gname, [])
        eligible = len(g_apps)
        if eligible == 0:
            continue
        shortlisted = sum(1 for a in g_apps if a.current_status == "Shortlisted")
        waitlisted = sum(1 for a in g_apps if a.current_status == "Waitlisted")
        rejected = sum(1 for a in g_apps if a.current_status == "Rejected")
        rate = shortlisted / eligible  # Full float precision
        declared_stats.append(
            {
                "group": gname,
                "is_undeclared": False,
                "eligible_count": eligible,
                "shortlisted_count": shortlisted,
                "waitlisted_count": waitlisted,
                "rejected_count": rejected,
                "selection_rate": rate,
                "selection_rate_pct": round(rate * 100, 1),
                "small_sample_warning": eligible < MIN_RELIABLE_GROUP_SAMPLE,
            }
        )

    declared_included_count = sum(g["eligible_count"] for g in declared_stats)
    undeclared_count = len(undeclared_apps)
    total_excluded = manual_review_excluded + pending_role_count + undeclared_count

    highest_rate = (
        max(g["selection_rate"] for g in declared_stats) if declared_stats else 0.0
    )

    breaches_detected = 0
    lowest_parity_ratio: float | None = None
    any_small_sample = any(g["small_sample_warning"] for g in declared_stats)

    if len(declared_stats) == 0:
        overall_outcome = "Insufficient Data"
    elif len(declared_stats) == 1:
        overall_outcome = "Insufficient Data"
        g = declared_stats[0]
        g["highest_selection_rate"] = highest_rate
        g["parity_ratio"] = None
        g["parity_ratio_pct"] = None
        g["status"] = "Single Group (Undefined)"
        g["formula"] = (
            f"{g['shortlisted_count']}/{g['eligible_count']} = {g['selection_rate_pct']}%; "
            "at least 2 declared groups required for parity comparison."
        )
    elif highest_rate == 0.0:
        overall_outcome = "Insufficient Data"
        for g in declared_stats:
            g["highest_selection_rate"] = 0.0
            g["parity_ratio"] = None
            g["parity_ratio_pct"] = None
            g["status"] = "Zero Shortlisted (Undefined)"
            g["formula"] = (
                f"0/{g['eligible_count']} = 0.0%; parity undefined when zero applications are shortlisted."
            )
    else:
        # Compare each group's selection rate with the highest group rate.
        # Full floating-point precision is used so ratios just below 0.80 still trigger a breach.
        for g in declared_stats:
            parity = g["selection_rate"] / highest_rate
            is_pass = parity >= FAIRNESS_THRESHOLD
            if not is_pass:
                breaches_detected += 1
            if lowest_parity_ratio is None or parity < lowest_parity_ratio:
                lowest_parity_ratio = parity
            g["highest_selection_rate"] = highest_rate
            g["parity_ratio"] = parity
            g["parity_ratio_pct"] = round(parity * 100, 1)
            g["status"] = "Pass" if is_pass else "Breach"
            g["formula"] = (
                f"Selection: {g['shortlisted_count']}/{g['eligible_count']} ({g['selection_rate_pct']}%) · "
                f"Parity: {g['selection_rate']:.4f} / {highest_rate:.4f} = {parity:.4f} ({g['parity_ratio_pct']}%)"
            )
        overall_outcome = "Breach Detected" if breaches_detected > 0 else "Pass"

    if undeclared_count > 0:
        u_short = sum(1 for a in undeclared_apps if a.current_status == "Shortlisted")
        u_wait = sum(1 for a in undeclared_apps if a.current_status == "Waitlisted")
        u_rej = sum(1 for a in undeclared_apps if a.current_status == "Rejected")
        u_rate = u_short / undeclared_count
        declared_stats.append(
            {
                "group": "Undeclared / Missing",
                "is_undeclared": True,
                "eligible_count": undeclared_count,
                "shortlisted_count": u_short,
                "waitlisted_count": u_wait,
                "rejected_count": u_rej,
                "selection_rate": u_rate,
                "selection_rate_pct": round(u_rate * 100, 1),
                "highest_selection_rate": highest_rate if declared_stats else None,
                "parity_ratio": None,
                "parity_ratio_pct": None,
                "status": "Excluded (Undeclared)",
                "small_sample_warning": undeclared_count < MIN_RELIABLE_GROUP_SAMPLE,
                "formula": (
                    f"{u_short}/{undeclared_count} ({round(u_rate * 100, 1)}%) — "
                    "reported separately from declared audit groups."
                ),
            }
        )

    now = datetime.now(timezone.utc)
    audit_run = FairnessAuditRun(
        audit_code=_next_audit_code(db),
        job_id=job.id,
        job_code=job.job_code,
        job_title=job.title,
        criteria_version=criteria_version,
        dimension=dimension,
        dimension_label=dim_cfg.label,
        date_from=date_from,
        date_to=date_to,
        trigger_type=trigger_type,
        triggered_by=triggered_by,
        overall_outcome=overall_outcome,
        groups_evaluated=len([g for g in declared_stats if not g["is_undeclared"]]),
        applications_included=declared_included_count,
        applications_excluded=total_excluded,
        exclusion_breakdown={
            "manual_review": manual_review_excluded,
            "pending_role_assignment": pending_role_count,
            "undeclared_group": undeclared_count,
        },
        lowest_parity_ratio=lowest_parity_ratio,
        breaches_detected=breaches_detected,
        mixed_criteria_versions=mixed_criteria_versions,
        small_sample_warning=any_small_sample,
        group_results=declared_stats,
        denominator_policy=DENOMINATOR_POLICY,
        notes=notes.strip(),
        created_at=now,
    )
    db.add(audit_run)
    db.flush()

    exec_event_type = (
        "scheduled_audit_executed" if trigger_type == "scheduled" else "audit_executed"
    )
    record_audit_event(
        db,
        event_type=exec_event_type,
        job_id=job.id,
        job_code=job.job_code,
        criteria_version=criteria_version,
        decision=overall_outcome,
        actor=triggered_by,
        description=(
            f"Executed {trigger_type} fairness audit {audit_run.audit_code} on {job.job_code} "
            f"({job.title}) for dimension '{dim_cfg.label}': {overall_outcome}. "
            f"Included {declared_included_count} completed application(s); excluded {total_excluded}."
        ),
    )

    if lowest_parity_ratio is not None:
        record_audit_event(
            db,
            event_type="audit_result",
            job_id=job.id,
            job_code=job.job_code,
            criteria_version=criteria_version,
            decision=overall_outcome,
            actor="Fairness Engine",
            description=(
                f"Audit {audit_run.audit_code} lowest parity ratio: {lowest_parity_ratio:.4f} "
                f"({round(lowest_parity_ratio * 100, 1)}%) against 80.0% threshold across "
                f"{audit_run.groups_evaluated} group(s)."
            ),
        )

    # Create or link breach investigations for every breached group
    for g in declared_stats:
        if g.get("status") != "Breach":
            continue
        record_audit_event(
            db,
            event_type="fairness_breach_detected",
            job_id=job.id,
            job_code=job.job_code,
            criteria_version=criteria_version,
            decision="Breach",
            actor="Fairness Engine",
            description=(
                f"Fairness breach detected in {audit_run.audit_code} for {job.job_code} "
                f"group '{g['group']}': parity ratio {g['parity_ratio']:.4f} "
                f"({g['parity_ratio_pct']}%) is below 80.0%."
            ),
        )

        existing_open = (
            db.query(FairnessInvestigation)
            .filter(
                FairnessInvestigation.job_id == job.id,
                FairnessInvestigation.dimension == dimension,
                FairnessInvestigation.affected_group == g["group"],
                FairnessInvestigation.status.in_(["Open", "Under Investigation"]),
            )
            .first()
        )
        if existing_open is None:
            inv = FairnessInvestigation(
                investigation_code=_next_investigation_code(db),
                audit_run_id=audit_run.id,
                job_id=job.id,
                job_code=job.job_code,
                job_title=job.title,
                dimension=dimension,
                affected_group=g["group"],
                detected_parity_ratio=float(g["parity_ratio"]),
                status="Open",
                assigned_reviewer="Lead Recruiter",
                resolution_history=[
                    {
                        "timestamp": now.isoformat(),
                        "actor": triggered_by,
                        "status": "Open",
                        "note": (
                            f"Created automatically from {audit_run.audit_code} "
                            f"(parity {g['parity_ratio_pct']}%)."
                        ),
                    }
                ],
                created_at=now,
                updated_at=now,
            )
            db.add(inv)
            db.flush()
            record_audit_event(
                db,
                event_type="investigation_created",
                job_id=job.id,
                job_code=job.job_code,
                criteria_version=criteria_version,
                decision="Open",
                actor=triggered_by,
                description=(
                    f"Opened breach investigation {inv.investigation_code} for {job.job_code} "
                    f"group '{g['group']}' ({g['parity_ratio_pct']}% parity)."
                ),
            )
        else:
            history = list(existing_open.resolution_history or [])
            history.append(
                {
                    "timestamp": now.isoformat(),
                    "actor": triggered_by,
                    "status": existing_open.status,
                    "note": (
                        f"Follow-up audit {audit_run.audit_code} also flagged breach "
                        f"({g['parity_ratio_pct']}% parity)."
                    ),
                }
            )
            existing_open.resolution_history = history
            existing_open.updated_at = now

    db.commit()
    db.refresh(audit_run)
    return audit_run


def update_investigation(
    db: Session,
    *,
    investigation_id: int,
    new_status: str,
    assigned_reviewer: str,
    suspected_cause: str | None,
    investigation_notes: str,
    corrective_action: str,
    follow_up_audit_id: int | None,
    actor_name: str,
) -> FairnessInvestigation:
    """Update investigation notes, corrective actions, or resolve after a follow-up audit."""
    inv = (
        db.query(FairnessInvestigation)
        .filter(FairnessInvestigation.id == investigation_id)
        .first()
    )
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Investigation {investigation_id} was not found.",
        )

    if new_status not in {"Open", "Under Investigation", "Resolved"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid investigation status.",
        )

    cleaned_action = corrective_action.strip()
    cleaned_notes = investigation_notes.strip()

    if new_status == "Resolved":
        if not cleaned_action or len(cleaned_action) < 12:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Document a meaningful corrective action (at least 12 characters) before resolving this investigation.",
            )
        if follow_up_audit_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Attach a follow-up fairness audit before resolving this investigation.",
            )
        follow_up = (
            db.query(FairnessAuditRun)
            .filter(FairnessAuditRun.id == follow_up_audit_id)
            .first()
        )
        if follow_up is None or follow_up.job_id != inv.job_id or follow_up.dimension != inv.dimension:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Follow-up audit must target the same job opening and audit dimension.",
            )
        if follow_up.id == inv.audit_run_id or ensure_utc(follow_up.created_at) < ensure_utc(inv.created_at):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Follow-up audit must be executed after the original breach was detected.",
            )
        if follow_up.overall_outcome == "Insufficient Data":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Cannot resolve investigation: follow-up audit {follow_up.audit_code} has "
                    "Insufficient Data and does not provide valid parity evidence."
                ),
            )
        affected_entry = next(
            (g for g in (follow_up.group_results or []) if g.get("group") == inv.affected_group),
            None,
        )
        if affected_entry is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Cannot resolve investigation: follow-up audit {follow_up.audit_code} "
                    f"does not include affected group '{inv.affected_group}'."
                ),
            )
        parity_val = affected_entry.get("parity_ratio")
        if parity_val is None or float(parity_val) < FAIRNESS_THRESHOLD or affected_entry.get("status") != "Pass":
            pct_str = (
                f"{affected_entry.get('parity_ratio_pct')}%"
                if affected_entry.get("parity_ratio_pct") is not None
                else "Undefined"
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Cannot resolve investigation: follow-up audit {follow_up.audit_code} reports "
                    f"'{inv.affected_group}' parity at {pct_str}, which does not meet the 80.0% fairness threshold."
                ),
            )
        if follow_up.overall_outcome != "Pass" or follow_up.breaches_detected > 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Cannot resolve investigation: follow-up audit {follow_up.audit_code} still "
                    f"reports {follow_up.overall_outcome} ({follow_up.breaches_detected} breach(es))."
                ),
            )

    now = datetime.now(timezone.utc)
    prev_action = inv.corrective_action
    inv.status = new_status
    inv.assigned_reviewer = assigned_reviewer.strip() or inv.assigned_reviewer
    inv.suspected_cause = suspected_cause
    inv.investigation_notes = cleaned_notes
    inv.corrective_action = cleaned_action
    inv.follow_up_audit_id = follow_up_audit_id
    inv.updated_at = now
    if new_status == "Resolved":
        inv.resolved_at = now

    history = list(inv.resolution_history or [])
    history.append(
        {
            "timestamp": now.isoformat(),
            "actor": actor_name,
            "status": new_status,
            "note": cleaned_notes or cleaned_action or f"Status set to {new_status}.",
        }
    )
    inv.resolution_history = history

    if cleaned_notes:
        record_audit_event(
            db,
            event_type="reviewer_notes_added",
            job_id=inv.job_id,
            job_code=inv.job_code,
            decision=new_status,
            actor=actor_name,
            description=f"Investigation {inv.investigation_code} notes updated: {cleaned_notes}",
        )

    if cleaned_action and cleaned_action != prev_action:
        record_audit_event(
            db,
            event_type="corrective_action_logged",
            job_id=inv.job_id,
            job_code=inv.job_code,
            decision=new_status,
            actor=actor_name,
            description=f"Corrective action recorded for {inv.investigation_code}: {cleaned_action}",
        )

    if new_status == "Resolved":
        record_audit_event(
            db,
            event_type="investigation_resolved",
            job_id=inv.job_id,
            job_code=inv.job_code,
            decision="Resolved",
            actor=actor_name,
            description=(
                f"Resolved investigation {inv.investigation_code} with follow-up audit "
                f"ID {follow_up_audit_id}. Corrective action: {cleaned_action}"
            ),
        )

    db.commit()
    db.refresh(inv)
    return inv


def update_candidate_audit_attributes(
    db: Session,
    *,
    candidate_id: int,
    attributes: dict[str, str | None],
    actor_name: str,
) -> Candidate:
    """Update explicitly declared synthetic audit metadata without altering screening outcomes."""
    cand = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if cand is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Candidate {candidate_id} was not found.",
        )

    current = dict(cand.audit_attributes or {})
    for key, val in attributes.items():
        if val is None or not str(val).strip():
            current.pop(key, None)
        else:
            current[key] = str(val).strip()

    cand.audit_attributes = current
    record_audit_event(
        db,
        event_type="audit_metadata_updated",
        candidate_code=cand.candidate_code,
        actor=actor_name,
        description=(
            f"Updated synthetic audit-group metadata for {cand.candidate_code} "
            "(screening scores and rankings unchanged)."
        ),
    )
    db.commit()
    db.refresh(cand)
    return cand
