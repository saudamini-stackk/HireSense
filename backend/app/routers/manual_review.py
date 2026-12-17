from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload

from app.core.datetime_utils import to_utc_iso
from app.core.security import get_current_user
from app.db.database import get_db
from app.models.candidate import Application, ManualReviewRecord
from app.models.user import User
from app.schemas.application import ManualRescreenRequest
from app.services.application_service import verify_and_rescreen_application

router = APIRouter(prefix="/api/manual-review", tags=["manual-review"])


@router.get("")
def get_manual_review_queue(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Fetch applications routed to manual review plus recent review history."""
    pending = (
        db.query(Application)
        .options(
            joinedload(Application.candidate),
            joinedload(Application.job),
            joinedload(Application.screening_records),
        )
        .filter(Application.current_status == "Manual review")
        .order_by(Application.applied_at.desc(), Application.id.desc())
        .all()
    )

    completed = (
        db.query(ManualReviewRecord)
        .options(
            joinedload(ManualReviewRecord.application).joinedload(Application.candidate),
            joinedload(ManualReviewRecord.application).joinedload(Application.job),
        )
        .order_by(ManualReviewRecord.created_at.desc(), ManualReviewRecord.id.desc())
        .limit(15)
        .all()
    )

    queue_items = []
    for app in pending:
        latest = app.screening_records[0] if app.screening_records else None
        queue_items.append(
            {
                "id": app.id,
                "application_code": app.application_code,
                "candidate_code": app.candidate.candidate_code,
                "job_id": app.job_id,
                "job_code": app.job.job_code,
                "job_title": app.job.title,
                "job_location": app.job.location,
                "remote_eligible": app.job.remote_eligible,
                "original_filename": app.original_filename,
                "file_type": app.file_type,
                "extracted_text": app.extracted_text,
                "parsing_confidence": app.parsing_confidence,
                "parsing_status": app.parsing_status,
                "parsing_reasons": app.parsing_reasons or [],
                "explanation": latest.explanation if latest else "",
                "extracted_fields": {
                    "full_name": app.parsed_name or app.candidate.full_name,
                    "email": app.parsed_email or "",
                    "phone": app.parsed_phone or "",
                    "location": app.parsed_location or "",
                    "skills": app.parsed_skills or [],
                    "experience_years": (
                        "" if app.parsed_experience_years is None else app.parsed_experience_years
                    ),
                },
                "date": app.applied_at.strftime("%d %b %Y"),
            }
        )

    history_items = []
    for mr in completed:
        app = mr.application
        history_items.append(
            {
                "id": mr.id,
                "application_id": mr.application_id,
                "application_code": app.application_code if app else "—",
                "candidate_code": app.candidate.candidate_code if app and app.candidate else "—",
                "candidate_name": app.candidate.full_name if app and app.candidate else "—",
                "job_title": app.job.title if app and app.job else "—",
                "reviewer_name": mr.reviewer_name,
                "reviewer_notes": mr.reviewer_notes,
                "original_values": mr.original_values,
                "corrected_values": mr.corrected_values,
                "new_decision": mr.new_decision,
                "new_score": mr.new_score,
                "created_at": to_utc_iso(mr.created_at),
            }
        )

    return {
        "queue": queue_items,
        "recent_reviews": history_items,
    }


@router.post("/{application_id}/rescreen")
def rescreen_manual_application(
    application_id: int,
    payload: ManualRescreenRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Save verified candidate fields and execute deterministic rescreening."""
    updated = verify_and_rescreen_application(
        db,
        application_id=application_id,
        full_name=payload.full_name,
        email=payload.email,
        phone=payload.phone,
        location=payload.location,
        skills=payload.skills,
        experience_years=payload.experience_years,
        reviewer_notes=payload.reviewer_notes,
        reviewer_name=current_user.full_name,
        reviewer_email=current_user.email,
    )
    latest = updated.screening_records[0] if updated.screening_records else None
    return {
        "application_id": updated.id,
        "application_code": updated.application_code,
        "candidate_code": updated.candidate.candidate_code,
        "new_decision": updated.current_status,
        "new_status_type": updated.current_status_type,
        "new_score": updated.current_score,
        "criteria_version": updated.current_criteria_version,
        "explanation": latest.explanation if latest else "",
    }
