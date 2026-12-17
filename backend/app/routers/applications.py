from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session, joinedload

from app.core.config import UPLOAD_DIR
from app.core.datetime_utils import to_utc_iso
from app.core.security import get_current_user
from app.db.database import get_db
from app.models.candidate import Application
from app.models.user import User
from app.services.application_service import process_bulk_uploads

router = APIRouter(prefix="/api/applications", tags=["applications"])


def _initials(name: str) -> str:
    parts = [p[0].upper() for p in name.split() if p]
    return "".join(parts[:2]) or "CA"


@router.get("")
def list_applications(
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """List recent uploaded and seeded applications from SQLite."""
    apps = (
        db.query(Application)
        .options(joinedload(Application.candidate), joinedload(Application.job))
        .order_by(Application.applied_at.desc(), Application.id.desc())
        .limit(limit)
        .all()
    )
    items = []
    for a in apps:
        name = a.candidate.full_name if a.candidate else "Unknown Candidate"
        items.append(
            {
                "id": a.id,
                "application_code": a.application_code,
                "candidate_code": a.candidate.candidate_code if a.candidate else "—",
                "name": name,
                "initials": _initials(name),
                "job_id": a.job_id,
                "job_code": a.job.job_code if a.job else "—",
                "job": a.job.title if a.job else "—",
                "original_filename": a.original_filename,
                "file_type": a.file_type,
                "parsing_confidence": a.parsing_confidence,
                "parsing_status": a.parsing_status,
                "score": a.current_score,
                "status": a.current_status,
                "type": a.current_status_type,
                "criteria_version": a.current_criteria_version,
                "date": a.applied_at.strftime("%d %b %Y"),
                "applied_at": to_utc_iso(a.applied_at),
            }
        )
    return {"applications": items, "total": len(items)}


@router.post("/upload")
async def upload_resumes(
    job_id: int = Form(...),
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Upload one or more PDF/DOCX/TXT resumes, parse deterministically, and screen."""
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Select at least one resume file to upload.",
        )
    return await process_bulk_uploads(
        db=db,
        job_id=job_id,
        files=files,
        actor_name=current_user.full_name,
    )


@router.get("/{application_id}/file")
def download_original_resume(
    application_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Securely download or view the original uploaded resume file."""
    app = db.query(Application).filter(Application.id == application_id).first()
    if app is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Application {application_id} was not found.",
        )
    upload_root = UPLOAD_DIR.resolve()
    file_path = (upload_root / app.stored_filename).resolve()
    if not file_path.is_relative_to(upload_root):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid resume file path.",
        )
    if not file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Original resume file is not available on disk.",
        )

    media_types = {
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "txt": "text/plain; charset=utf-8",
    }
    return FileResponse(
        path=str(file_path),
        media_type=media_types.get(app.file_type, "application/octet-stream"),
        filename=app.original_filename,
    )
