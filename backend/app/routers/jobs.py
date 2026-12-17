from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session, joinedload

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.candidate import Application
from app.models.user import User
from app.schemas.job import (
    CriteriaCreate,
    JobCreate,
    JobCriteriaVersionResponse,
    JobListResponse,
    JobResponse,
    JobStatusUpdate,
    JobUpdate,
)
from app.services import job_service
from app.services.ranking_service import compute_job_rankings

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def _initials(name: str) -> str:
    parts = [p[0].upper() for p in name.split() if p]
    return "".join(parts[:2]) or "CA"


@router.get("", response_model=JobListResponse)
def get_jobs(
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    department: str | None = Query(default=None),
    location: str | None = Query(default=None),
    remote_eligible: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """List job openings with filters and live summary counts."""
    return job_service.list_jobs(
        db=db,
        search=search,
        status_filter=status_filter,
        department=department,
        location=location,
        remote_eligible=remote_eligible,
    )


@router.post("", response_model=JobResponse, status_code=status.HTTP_201_CREATED)
def create_job(
    payload: JobCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a new job opening and its initial v1 screening criteria."""
    return job_service.create_job(db=db, payload=payload, created_by=current_user.full_name)


@router.get("/{job_id}", response_model=JobResponse)
def get_job(
    job_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Fetch full details and criteria version history for one job."""
    job = job_service.get_job_or_404(db, job_id)
    live_count = db.query(Application.id).filter(Application.job_id == job.id).count()
    return job_service.serialize_job(job, live_count)


@router.put("/{job_id}", response_model=JobResponse)
def update_job(
    job_id: int,
    payload: JobUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update job metadata and create a new criteria version if criteria changed."""
    return job_service.update_job(
        db=db,
        job_id=job_id,
        payload=payload,
        updated_by=current_user.full_name,
    )


@router.post("/{job_id}/criteria", response_model=JobResponse, status_code=status.HTTP_201_CREATED)
def add_criteria_version(
    job_id: int,
    payload: CriteriaCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Append a new versioned screening criteria snapshot without overwriting history."""
    return job_service.create_criteria_version(
        db=db,
        job_id=job_id,
        payload=payload,
        created_by=current_user.full_name,
    )


@router.get("/{job_id}/criteria-versions", response_model=list[JobCriteriaVersionResponse])
def get_criteria_versions(
    job_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Retrieve historical screening criteria versions for audit traceability."""
    job = job_service.get_job_or_404(db, job_id)
    return job_service.serialize_job(job).criteria_versions


@router.patch("/{job_id}/status", response_model=JobResponse)
def update_job_status(
    job_id: int,
    payload: JobStatusUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Close or reopen an existing job opening."""
    return job_service.set_job_status(db=db, job_id=job_id, new_status=payload.status)


@router.get("/{job_id}/candidates")
def get_job_candidates(
    job_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Return real database candidate applications associated with the selected job."""
    job = job_service.get_job_or_404(db, job_id)
    apps = (
        db.query(Application)
        .options(
            joinedload(Application.candidate),
            joinedload(Application.screening_records),
        )
        .filter(Application.job_id == job.id)
        .order_by(Application.applied_at.desc(), Application.id.desc())
        .all()
    )
    rankings = compute_job_rankings(apps)
    candidates = []
    for a in apps:
        name = a.submitted_name or (a.candidate.full_name if a.candidate else "Unknown Candidate")
        rank_info = rankings.get(
            a.id,
            {"rank": None, "rank_display": "Not Ranked", "is_ranked": False, "is_tied": False, "tie_note": None},
        )
        candidates.append(
            {
                "id": a.id,
                "candidate_code": a.candidate.candidate_code if a.candidate else "—",
                "name": name,
                "initials": _initials(name),
                "job": job.title,
                "score": a.current_score,
                "status": a.current_status,
                "type": a.current_status_type,
                "rank": rank_info["rank"],
                "rank_display": rank_info["rank_display"],
                "is_ranked": rank_info["is_ranked"],
                "is_tied": rank_info["is_tied"],
                "tie_note": rank_info["tie_note"],
                "date": a.applied_at.strftime("%d %b %Y"),
            }
        )

    return {
        "job_id": job.id,
        "job_code": job.job_code,
        "job_title": job.title,
        "is_preview": False,
        "candidates": candidates,
    }
