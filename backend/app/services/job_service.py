from datetime import datetime, timezone
from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.models.candidate import Application
from app.models.job import Job, JobCriteriaVersion
from app.services.audit_service import record_audit_event
from app.schemas.job import (
    CriteriaCreate,
    JobCreate,
    JobCriteriaVersionResponse,
    JobListResponse,
    JobResponse,
    JobSummaryStats,
    JobUpdate,
)


def serialize_job(job: Job, live_app_count: int | None = None) -> JobResponse:
    versions = sorted(
        job.criteria_versions,
        key=lambda v: v.version_number,
        reverse=True,
    )
    active_criteria = versions[0] if versions else None
    return JobResponse(
        id=job.id,
        job_code=job.job_code,
        title=job.title,
        department=job.department,
        description=job.description,
        location=job.location,
        remote_eligible=job.remote_eligible,
        status=job.status,
        current_version=job.current_version,
        application_count=live_app_count if live_app_count is not None else job.application_count,
        created_at=job.created_at,
        updated_at=job.updated_at,
        active_criteria=(
            JobCriteriaVersionResponse.model_validate(active_criteria)
            if active_criteria
            else None
        ),
        criteria_versions=[
            JobCriteriaVersionResponse.model_validate(v) for v in versions
        ],
    )


def _next_job_code(db: Session) -> str:
    max_id = db.query(func.max(Job.id)).scalar() or 0
    candidate_num = max_id + 1
    while True:
        code = f"JOB-{candidate_num:03d}"
        exists = db.query(Job.id).filter(Job.job_code == code).first()
        if not exists:
            return code
        candidate_num += 1


def get_job_or_404(db: Session, job_id: int) -> Job:
    job = (
        db.query(Job)
        .options(joinedload(Job.criteria_versions))
        .filter(Job.id == job_id)
        .first()
    )
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job opening {job_id} was not found.",
        )
    return job


def list_jobs(
    db: Session,
    search: str | None = None,
    status_filter: str | None = None,
    department: str | None = None,
    location: str | None = None,
    remote_eligible: bool | None = None,
) -> JobListResponse:
    all_jobs = (
        db.query(Job)
        .options(joinedload(Job.criteria_versions))
        .order_by(Job.updated_at.desc(), Job.id.desc())
        .all()
    )

    counts_by_job = dict(
        db.query(Application.job_id, func.count(Application.id))
        .group_by(Application.job_id)
        .all()
    )

    departments = sorted({j.department for j in all_jobs})
    locations = sorted({j.location for j in all_jobs})
    active_count = sum(1 for j in all_jobs if j.status == "active")
    closed_count = sum(1 for j in all_jobs if j.status == "closed")
    total_versions = sum(len(j.criteria_versions) for j in all_jobs)

    filtered: list[Job] = []
    q = (search or "").strip().lower()

    for job in all_jobs:
        if status_filter and status_filter != "all" and job.status != status_filter:
            continue
        if department and department != "all" and job.department != department:
            continue
        if location and location != "all" and job.location != location:
            continue
        if remote_eligible is not None and job.remote_eligible != remote_eligible:
            continue
        if q:
            active_skills = []
            if job.criteria_versions:
                latest = max(job.criteria_versions, key=lambda v: v.version_number)
                active_skills = latest.mandatory_skills or []
            haystack = " ".join(
                [job.job_code, job.title, job.department, job.location, *active_skills]
            ).lower()
            if q not in haystack:
                continue
        filtered.append(job)

    return JobListResponse(
        jobs=[serialize_job(j, counts_by_job.get(j.id, 0)) for j in filtered],
        summary=JobSummaryStats(
            total=len(all_jobs),
            active=active_count,
            closed=closed_count,
            total_criteria_versions=total_versions,
            departments=departments,
            locations=locations,
        ),
    )


def create_job(db: Session, payload: JobCreate, created_by: str) -> JobResponse:
    now = datetime.now(timezone.utc)
    job = Job(
        job_code=_next_job_code(db),
        title=payload.title,
        department=payload.department,
        description=payload.description,
        location=payload.location,
        remote_eligible=payload.remote_eligible,
        status="active",
        current_version=1,
        application_count=0,
        created_at=now,
        updated_at=now,
    )
    db.add(job)
    db.flush()

    criteria = JobCriteriaVersion(
        job_id=job.id,
        version_number=1,
        mandatory_skills=payload.mandatory_skills,
        experience_bands=[b.model_dump() for b in payload.experience_bands],
        screening_threshold=payload.screening_threshold,
        job_location=payload.location,
        remote_eligible=payload.remote_eligible,
        change_note=payload.change_note or "Initial screening criteria",
        created_by=created_by,
        created_at=now,
    )
    db.add(criteria)
    db.commit()

    return serialize_job(get_job_or_404(db, job.id))


def _criteria_changed(
    latest: JobCriteriaVersion | None,
    mandatory_skills: list[str],
    experience_bands: list[dict],
    screening_threshold: int,
    job_location: str,
    remote_eligible: bool,
    fallback_location: str | None = None,
    fallback_remote: bool | None = None,
) -> bool:
    """Return True only when a screening-relevant condition differs from the active snapshot."""
    if latest is None:
        return True
    prev_location = latest.job_location if latest.job_location is not None else fallback_location
    prev_remote = (
        latest.remote_eligible if latest.remote_eligible is not None else fallback_remote
    )
    return (
        latest.mandatory_skills != mandatory_skills
        or latest.experience_bands != experience_bands
        or latest.screening_threshold != screening_threshold
        or prev_location != job_location
        or bool(prev_remote) != bool(remote_eligible)
    )


def update_job(
    db: Session,
    job_id: int,
    payload: JobUpdate,
    updated_by: str,
) -> JobResponse:
    job = get_job_or_404(db, job_id)
    now = datetime.now(timezone.utc)
    prev_location = job.location
    prev_remote = bool(job.remote_eligible)

    job.title = payload.title
    job.department = payload.department
    job.description = payload.description
    job.location = payload.location
    job.remote_eligible = payload.remote_eligible
    job.updated_at = now

    latest = (
        max(job.criteria_versions, key=lambda v: v.version_number)
        if job.criteria_versions
        else None
    )
    new_skills = (
        payload.mandatory_skills
        if payload.mandatory_skills is not None
        else (latest.mandatory_skills if latest else [])
    )
    new_bands = (
        [b.model_dump() for b in payload.experience_bands]
        if payload.experience_bands is not None
        else (latest.experience_bands if latest else [])
    )
    new_threshold = (
        payload.screening_threshold
        if payload.screening_threshold is not None
        else (latest.screening_threshold if latest else 70)
    )

    if _criteria_changed(
        latest,
        new_skills,
        new_bands,
        new_threshold,
        payload.location,
        payload.remote_eligible,
        fallback_location=prev_location,
        fallback_remote=prev_remote,
    ):
        next_version = job.current_version + 1
        job.current_version = next_version
        note = payload.change_note or f"Updated screening criteria (v{next_version})"
        db.add(
            JobCriteriaVersion(
                job_id=job.id,
                version_number=next_version,
                mandatory_skills=new_skills,
                experience_bands=new_bands,
                screening_threshold=new_threshold,
                job_location=payload.location,
                remote_eligible=payload.remote_eligible,
                change_note=note,
                created_by=updated_by,
                created_at=now,
            )
        )
        record_audit_event(
            db,
            event_type="criteria_version_created",
            job_id=job.id,
            job_code=job.job_code,
            criteria_version=next_version,
            actor=updated_by,
            description=f"Created screening criteria v{next_version} for {job.job_code} ({job.title}): {note}",
        )

    db.commit()
    return serialize_job(get_job_or_404(db, job.id))


def create_criteria_version(
    db: Session,
    job_id: int,
    payload: CriteriaCreate,
    created_by: str,
) -> JobResponse:
    job = get_job_or_404(db, job_id)
    now = datetime.now(timezone.utc)
    latest = (
        max(job.criteria_versions, key=lambda v: v.version_number)
        if job.criteria_versions
        else None
    )
    new_bands = [b.model_dump() for b in payload.experience_bands]
    target_location = payload.job_location if payload.job_location is not None else job.location
    target_remote = (
        payload.remote_eligible
        if payload.remote_eligible is not None
        else bool(job.remote_eligible)
    )

    if not _criteria_changed(
        latest,
        payload.mandatory_skills,
        new_bands,
        payload.screening_threshold,
        target_location,
        target_remote,
        fallback_location=job.location,
        fallback_remote=bool(job.remote_eligible),
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New criteria must differ from the active version before saving a revision.",
        )

    next_version = job.current_version + 1
    job.location = target_location
    job.remote_eligible = target_remote
    job.current_version = next_version
    job.updated_at = now
    note = payload.change_note or f"Criteria revision v{next_version}"

    db.add(
        JobCriteriaVersion(
            job_id=job.id,
            version_number=next_version,
            mandatory_skills=payload.mandatory_skills,
            experience_bands=new_bands,
            screening_threshold=payload.screening_threshold,
            job_location=target_location,
            remote_eligible=target_remote,
            change_note=note,
            created_by=created_by,
            created_at=now,
        )
    )
    record_audit_event(
        db,
        event_type="criteria_version_created",
        job_id=job.id,
        job_code=job.job_code,
        criteria_version=next_version,
        actor=created_by,
        description=f"Created screening criteria v{next_version} for {job.job_code} ({job.title}): {note}",
    )
    db.commit()
    return serialize_job(get_job_or_404(db, job.id))


def set_job_status(db: Session, job_id: int, new_status: str) -> JobResponse:
    job = get_job_or_404(db, job_id)
    job.status = new_status
    job.updated_at = datetime.now(timezone.utc)
    db.commit()
    return serialize_job(get_job_or_404(db, job.id))
