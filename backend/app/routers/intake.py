from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.datetime_utils import to_utc_iso
from app.core.security import get_current_user
from app.db.database import get_db
from app.models.candidate import Application
from app.models.intake import IntakeStagedResume
from app.models.job import Job
from app.models.user import User
from app.schemas.intake import (
    IntakeAssignRequest,
    IntakeBulkConfirmRequest,
    IntakeConfirmRequest,
)
from app.services.application_service import (
    confirm_staged_intake_item,
    process_smart_bulk_uploads,
)
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/api/intake", tags=["smart-intake"])


@router.get("")
def list_intake_staging(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Return persistent smart-intake staged items (pending and recently resolved)."""
    staged_items = (
        db.query(IntakeStagedResume)
        .order_by(IntakeStagedResume.created_at.desc(), IntakeStagedResume.id.desc())
        .limit(100)
        .all()
    )
    jobs_by_id = {j.id: j for j in db.query(Job).all()}
    app_ids = [s.application_id for s in staged_items if s.application_id is not None]
    apps_by_id = (
        {a.id: a for a in db.query(Application).filter(Application.id.in_(app_ids)).all()}
        if app_ids
        else {}
    )

    pending = []
    resolved = []

    for item in staged_items:
        suggested_job = jobs_by_id.get(item.suggested_job_id)
        assigned_job = jobs_by_id.get(item.assigned_job_id)
        linked_app = apps_by_id.get(item.application_id)

        payload = {
            "id": item.id,
            "intake_code": item.intake_code,
            "batch_id": item.batch_id,
            "original_filename": item.original_filename,
            "file_type": item.file_type,
            "extracted_name": item.parsed_name or "Unknown",
            "extracted_email": item.parsed_email,
            "extracted_skills": item.parsed_skills or [],
            "parsing_confidence": item.parsing_confidence,
            "parsing_status": item.parsing_status,
            "declared_role": item.declared_role,
            "suggested_job_id": item.suggested_job_id,
            "suggested_job_label": (
                f"{suggested_job.job_code} — {suggested_job.title}" if suggested_job else None
            ),
            "assigned_job_id": item.assigned_job_id,
            "assigned_job_label": (
                f"{assigned_job.job_code} — {assigned_job.title}" if assigned_job else None
            ),
            "assignment_status": item.assignment_status,
            "role_match_confidence": item.role_match_confidence,
            "role_match_evidence": item.role_match_evidence,
            "resolution_state": item.resolution_state,
            "application_id": item.application_id,
            "application_code": linked_app.application_code if linked_app else None,
            "decision": linked_app.current_status if linked_app else None,
            "decision_type": linked_app.current_status_type if linked_app else None,
            "score": linked_app.current_score if linked_app else None,
            "created_at": to_utc_iso(item.created_at),
        }
        if item.resolution_state == "pending":
            pending.append(payload)
        else:
            resolved.append(payload)

    return {
        "pending": pending,
        "resolved": resolved[:25],
        "pending_count": len(pending),
    }


@router.post("/smart-upload")
async def smart_bulk_upload(
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Upload resumes across mixed roles without preselecting a job opening."""
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Select at least one resume file to upload.",
        )
    return await process_smart_bulk_uploads(
        db=db,
        files=files,
        actor_name=current_user.full_name,
    )


@router.patch("/{intake_id}/assignment")
def update_staged_assignment(
    intake_id: int,
    payload: IntakeAssignRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Persist a recruiter's job selection on a pending staged item prior to screening."""
    staged = (
        db.query(IntakeStagedResume)
        .filter(IntakeStagedResume.id == intake_id)
        .first()
    )
    if staged is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Staged intake item {intake_id} was not found.",
        )
    if staged.resolution_state != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only pending intake items can be reassigned.",
        )

    if payload.job_id is not None:
        job = db.query(Job).filter(Job.id == payload.job_id, Job.status == "active").first()
        if job is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Selected job opening is invalid or closed.",
            )
        staged.assigned_job_id = job.id
        record_audit_event(
            db,
            event_type="assignment_corrected",
            job_id=job.id,
            job_code=job.job_code,
            actor=current_user.full_name,
            description=(
                f"Updated pending assignment for {staged.intake_code} "
                f"({staged.original_filename}) to {job.job_code} ({job.title})."
            ),
        )
    else:
        staged.assigned_job_id = None

    db.commit()
    return {"status": "ok", "intake_id": staged.id, "assigned_job_id": staged.assigned_job_id}


@router.post("/{intake_id}/confirm")
def confirm_staged_item(
    intake_id: int,
    payload: IntakeConfirmRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Confirm a staged resume's job assignment and run screening."""
    return confirm_staged_intake_item(
        db,
        intake_id=intake_id,
        job_id=payload.job_id,
        actor_name=current_user.full_name,
    )


@router.post("/bulk-confirm")
def bulk_confirm_staged_items(
    payload: IntakeBulkConfirmRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Confirm and screen multiple resolved staged intake items in one batch."""
    results = []
    for item in payload.items:
        try:
            res = confirm_staged_intake_item(
                db,
                intake_id=item.intake_id,
                job_id=item.job_id,
                actor_name=current_user.full_name,
            )
            results.append(res)
        except HTTPException as exc:
            results.append(
                {
                    "intake_id": item.intake_id,
                    "status": "error",
                    "message": exc.detail,
                }
            )
    return {"results": results}
