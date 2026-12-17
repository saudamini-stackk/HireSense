from collections import defaultdict
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload

from app.core.datetime_utils import ensure_utc, to_utc_iso
from app.core.security import get_current_user
from app.db.database import get_db
from app.models.candidate import Application, Candidate
from app.models.fairness import FairnessAuditRun, FairnessInvestigation
from app.models.intake import IntakeStagedResume
from app.models.job import Job
from app.models.user import User
from app.schemas.dashboard import (
    ActivityPoint,
    DashboardJobSnapshot,
    DashboardSummaryResponse,
    DepartmentCount,
    DistributionPoint,
    FairnessDashboardStats,
    MeasuredParsingStats,
    RecentApplicationItem,
)

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


def _initials(name: str) -> str:
    parts = [p[0].upper() for p in name.split() if p]
    return "".join(parts[:2]) or "CA"


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Return live SQLite job, candidate, application, intake staging, and parsing metrics."""
    jobs = (
        db.query(Job)
        .options(joinedload(Job.criteria_versions))
        .order_by(Job.updated_at.desc(), Job.id.desc())
        .all()
    )
    applications = (
        db.query(Application)
        .options(joinedload(Application.candidate), joinedload(Application.job))
        .order_by(Application.applied_at.desc(), Application.id.desc())
        .all()
    )
    unique_candidates = db.query(Candidate.id).count()
    pending_role_assignments = (
        db.query(IntakeStagedResume.id)
        .filter(IntakeStagedResume.resolution_state == "pending")
        .count()
    )

    apps_per_job: dict[int, int] = defaultdict(int)
    for app in applications:
        apps_per_job[app.job_id] += 1

    dept_map: dict[str, dict[str, int]] = defaultdict(lambda: {"active": 0, "closed": 0})
    total_versions = 0
    for job in jobs:
        total_versions += len(job.criteria_versions)
        if job.status == "active":
            dept_map[job.department]["active"] += 1
        else:
            dept_map[job.department]["closed"] += 1

    departments = [
        DepartmentCount(
            department=dept,
            active=counts["active"],
            closed=counts["closed"],
            total=counts["active"] + counts["closed"],
        )
        for dept, counts in sorted(dept_map.items())
    ]

    recent_jobs: list[DashboardJobSnapshot] = []
    for job in jobs[:5]:
        latest = (
            max(job.criteria_versions, key=lambda v: v.version_number)
            if job.criteria_versions
            else None
        )
        recent_jobs.append(
            DashboardJobSnapshot(
                id=job.id,
                job_code=job.job_code,
                title=job.title,
                department=job.department,
                location=job.location,
                remote_eligible=job.remote_eligible,
                status=job.status,
                current_version=job.current_version,
                screening_threshold=latest.screening_threshold if latest else 70,
                application_count=apps_per_job.get(job.id, 0),
            )
        )

    shortlisted_count = sum(1 for a in applications if a.current_status == "Shortlisted")
    waitlisted_count = sum(1 for a in applications if a.current_status == "Waitlisted")
    rejected_count = sum(1 for a in applications if a.current_status == "Rejected")
    manual_review_count = sum(1 for a in applications if a.current_status == "Manual review")

    # Measured automated confidence-threshold metric (>= 0.60) using original parser results only
    total_apps = len(applications)
    clean_parsed = sum(
        1
        for a in applications
        if (a.original_parsing_status or a.parsing_status) == "parsed"
        and (
            a.original_parsing_confidence
            if a.original_parsing_confidence is not None
            else a.parsing_confidence
        )
        >= 0.6
    )
    low_or_failed = total_apps - clean_parsed
    measured_rate = round((clean_parsed / total_apps) * 100, 1) if total_apps else 0.0
    avg_conf = (
        round(
            sum(
                (
                    a.original_parsing_confidence
                    if a.original_parsing_confidence is not None
                    else a.parsing_confidence
                )
                for a in applications
            )
            / total_apps,
            2,
        )
        if total_apps
        else 0.0
    )

    ist_tz = ZoneInfo("Asia/Kolkata")
    daily_buckets: dict[str, dict[str, int]] = {}
    for app in sorted(applications, key=lambda a: a.applied_at):
        local_dt = ensure_utc(app.applied_at).astimezone(ist_tz)
        day_label = local_dt.strftime("%d %b")
        if day_label not in daily_buckets:
            daily_buckets[day_label] = {"received": 0, "shortlisted": 0}
        daily_buckets[day_label]["received"] += 1
        if app.current_status == "Shortlisted":
            daily_buckets[day_label]["shortlisted"] += 1

    activity_series = [
        ActivityPoint(label=day, received=vals["received"], shortlisted=vals["shortlisted"])
        for day, vals in daily_buckets.items()
    ]

    screening_distribution = [
        DistributionPoint(name="Shortlisted", value=shortlisted_count, type="short", color="#171717"),
        DistributionPoint(name="Waitlisted", value=waitlisted_count, type="wait", color="#5c5952"),
        DistributionPoint(name="Rejected", value=rejected_count, type="reject", color="#a39e95"),
        DistributionPoint(name="Manual review", value=manual_review_count, type="review", color="#d8d4cc"),
    ]

    recent_applications = [
        RecentApplicationItem(
            id=a.id,
            application_code=a.application_code,
            candidate_code=a.candidate.candidate_code if a.candidate else "—",
            name=a.submitted_name or (a.candidate.full_name if a.candidate else "Unknown Candidate"),
            initials=_initials(
                a.submitted_name or (a.candidate.full_name if a.candidate else "CA")
            ),
            job=a.job.title if a.job else "—",
            job_code=a.job.job_code if a.job else "—",
            score=a.current_score,
            status=a.current_status,
            type=a.current_status_type,
            date=a.applied_at.strftime("%d %b %Y"),
            parsing_confidence=a.parsing_confidence,
        )
        for a in applications[:5]
    ]

    active_jobs = sum(1 for j in jobs if j.status == "active")
    closed_jobs = sum(1 for j in jobs if j.status == "closed")

    latest_audit = (
        db.query(FairnessAuditRun)
        .order_by(FairnessAuditRun.created_at.desc(), FairnessAuditRun.id.desc())
        .first()
    )
    total_audits_count = db.query(FairnessAuditRun.id).count()
    open_investigations_count = (
        db.query(FairnessInvestigation.id)
        .filter(FairnessInvestigation.status.in_(["Open", "Under Investigation"]))
        .count()
    )

    fairness_stats = FairnessDashboardStats(
        has_audits=latest_audit is not None,
        latest_audit_code=latest_audit.audit_code if latest_audit else None,
        latest_job_code=latest_audit.job_code if latest_audit else None,
        latest_outcome=latest_audit.overall_outcome if latest_audit else "Not Yet Audited",
        latest_lowest_parity_pct=(
            round(latest_audit.lowest_parity_ratio * 100, 1)
            if latest_audit and latest_audit.lowest_parity_ratio is not None
            else None
        ),
        latest_audit_at=to_utc_iso(latest_audit.created_at) if latest_audit else None,
        open_investigations_count=open_investigations_count,
        total_audits_count=total_audits_count,
    )

    return DashboardSummaryResponse(
        total_jobs=len(jobs),
        active_jobs=active_jobs,
        closed_jobs=closed_jobs,
        total_criteria_versions=total_versions,
        unique_candidates=unique_candidates,
        total_applications=total_apps,
        shortlisted_count=shortlisted_count,
        waitlisted_count=waitlisted_count,
        rejected_count=rejected_count,
        manual_review_count=manual_review_count,
        pending_role_assignments=pending_role_assignments,
        fairness=fairness_stats,
        measured_parsing=MeasuredParsingStats(
            total_evaluated=total_apps,
            cleanly_parsed=clean_parsed,
            low_confidence_or_failed=low_or_failed,
            measured_success_rate_pct=measured_rate,
            avg_confidence=avg_conf,
            metric_label="Measured confidence-threshold pass rate (≥ 0.60)",
        ),
        activity_series=activity_series,
        screening_distribution=screening_distribution,
        recent_applications=recent_applications,
        jobs_by_department=departments,
        recent_jobs=recent_jobs,
        baselines={
            "parsing_baseline_pct": 71,
            "source": "Historical case study baseline (not directly comparable to synthetic demo batch)",
        },
        targets={
            "fairness_threshold_pct": 80,
            "parsing_confidence_cutoff": "0.6",
            "silent_failures_target": 0,
            "source": "Proposed system quality targets",
        },
    )
