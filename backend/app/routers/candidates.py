import csv
import io
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, joinedload

from app.core.csv_utils import sanitize_csv_cell
from app.core.datetime_utils import to_utc_iso
from app.core.security import get_current_user
from app.db.database import get_db
from app.models.candidate import Application, Candidate
from app.models.user import User
from app.services.ranking_service import (
    STATUS_PRIORITY,
    build_comparison_explanation,
    compute_job_rankings,
    get_application_experience_years,
)

router = APIRouter(prefix="/api/candidates", tags=["candidates"])


def _initials(name: str) -> str:
    parts = [p[0].upper() for p in name.split() if p]
    return "".join(parts[:2]) or "CA"


def _filter_and_sort_applications(
    db: Session,
    *,
    search: str | None,
    status_filter: str | None,
    job_id: int | None,
    sort_by: str,
    sort_dir: str,
) -> tuple[list[dict], dict, int]:
    all_apps = (
        db.query(Application)
        .options(
            joinedload(Application.candidate),
            joinedload(Application.job),
            joinedload(Application.screening_records),
        )
        .all()
    )
    rankings = compute_job_rankings(all_apps)
    unique_candidates_count = db.query(Candidate.id).count()

    q = (search or "").strip().lower()
    filtered: list[Application] = []

    for app in all_apps:
        if (
            status_filter
            and status_filter not in ("All Applications", "All candidates")
            and app.current_status != status_filter
        ):
            continue
        if job_id is not None and app.job_id != job_id:
            continue
        if q:
            haystack = " ".join(
                [
                    app.candidate.full_name if app.candidate else "",
                    app.candidate.candidate_code if app.candidate else "",
                    app.candidate.email or "" if app.candidate else "",
                    app.application_code,
                    app.job.title if app.job else "",
                    app.job.job_code if app.job else "",
                ]
            ).lower()
            if q not in haystack:
                continue
        filtered.append(app)

    reverse = sort_dir == "desc"
    if sort_by == "score":
        filtered.sort(
            key=lambda a: (
                a.current_score is not None,
                a.current_score if a.current_score is not None else -1,
                a.applied_at,
            ),
            reverse=reverse,
        )
    elif sort_by == "rank":
        # Ranked eligible applications always appear ahead of unranked ("Not ranked") records.
        filtered.sort(
            key=lambda a: (
                rankings[a.id]["rank"] is None,
                a.job_id,
                (
                    -(rankings[a.id]["rank"])
                    if reverse and rankings[a.id]["rank"] is not None
                    else (rankings[a.id]["rank"] if rankings[a.id]["rank"] is not None else 999999)
                ),
                STATUS_PRIORITY.get(a.current_status, 9),
                a.applied_at,
            )
        )
    else:
        filtered.sort(key=lambda a: (a.applied_at, a.id), reverse=reverse)

    serialized = []
    for app in filtered:
        cand = app.candidate
        job = app.job
        rank_info = rankings.get(
            app.id,
            {
                "rank": None,
                "rank_display": "Not Ranked",
                "is_ranked": False,
                "total_in_job": 1,
                "total_ranked_in_job": 0,
                "is_tied": False,
                "tie_note": None,
            },
        )
        name = cand.full_name if cand else "Unknown Candidate"
        serialized.append(
            {
                "id": app.id,
                "application_code": app.application_code,
                "candidate_id": cand.id if cand else None,
                "candidate_code": cand.candidate_code if cand else "—",
                "name": name,
                "initials": _initials(name),
                "email": cand.email if cand else None,
                "location": app.parsed_location or (cand.location if cand else None),
                "experience_years": get_application_experience_years(app),
                "skills": app.parsed_skills if app.parsed_skills else (cand.skills if cand else []),
                "job_id": app.job_id,
                "job_code": job.job_code if job else "—",
                "job": job.title if job else "—",
                "score": app.current_score,
                "status": app.current_status,
                "type": app.current_status_type,
                "criteria_version": app.current_criteria_version,
                "parsing_confidence": app.parsing_confidence,
                "parsing_status": app.parsing_status,
                "intake_source": app.intake_source,
                "rank": rank_info["rank"],
                "rank_display": rank_info["rank_display"],
                "is_ranked": rank_info["is_ranked"],
                "total_in_job": rank_info["total_in_job"],
                "total_ranked_in_job": rank_info["total_ranked_in_job"],
                "is_tied": rank_info["is_tied"],
                "tie_note": rank_info["tie_note"],
                "date": app.applied_at.strftime("%d %b %Y"),
                "applied_at": to_utc_iso(app.applied_at),
            }
        )

    status_counts = {
        "All Applications": len(all_apps),
        "All candidates": len(all_apps),
        "Shortlisted": sum(1 for a in all_apps if a.current_status == "Shortlisted"),
        "Waitlisted": sum(1 for a in all_apps if a.current_status == "Waitlisted"),
        "Rejected": sum(1 for a in all_apps if a.current_status == "Rejected"),
        "Manual review": sum(1 for a in all_apps if a.current_status == "Manual review"),
    }
    return serialized, status_counts, unique_candidates_count


@router.get("")
def list_candidates(
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default="All candidates", alias="status"),
    job_id: int | None = Query(default=None),
    sort_by: str = Query(default="date", pattern="^(date|score|rank)$"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """List screened and queued candidate applications with pagination and ranking."""
    items, status_counts, unique_candidates = _filter_and_sort_applications(
        db,
        search=search,
        status_filter=status_filter,
        job_id=job_id,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    total = len(items)
    total_pages = max(1, (total + page_size - 1) // page_size)
    safe_page = min(page, total_pages)
    start = (safe_page - 1) * page_size
    paginated = items[start : start + page_size]

    return {
        "items": paginated,
        "total": total,
        "unique_candidates": unique_candidates,
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
        "status_counts": status_counts,
    }


@router.get("/export")
def export_candidates_csv(
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default="All candidates", alias="status"),
    job_id: int | None = Query(default=None),
    sort_by: str = Query(default="date", pattern="^(date|score|rank)$"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Export filtered candidate screening records as a CSV file."""
    items, _, _ = _filter_and_sort_applications(
        db,
        search=search,
        status_filter=status_filter,
        job_id=job_id,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Candidate ID",
            "Application ID",
            "Name",
            "Email",
            "Job Code",
            "Applied Position",
            "Job Rank",
            "Score",
            "Status",
            "Criteria Version",
            "Parsing Confidence",
            "Experience Years",
            "Location",
            "Applied Date",
        ]
    )
    for row in items:
        writer.writerow(
            [
                sanitize_csv_cell(row["candidate_code"]),
                sanitize_csv_cell(row["application_code"]),
                sanitize_csv_cell(row["name"]),
                sanitize_csv_cell(row["email"] or ""),
                sanitize_csv_cell(row["job_code"]),
                sanitize_csv_cell(row["job"]),
                sanitize_csv_cell(row["rank_display"]),
                sanitize_csv_cell("" if row["score"] is None else f"{row['score']}/100"),
                sanitize_csv_cell(row["status"]),
                sanitize_csv_cell(f"v{row['criteria_version']}" if row["criteria_version"] else ""),
                sanitize_csv_cell(f"{row['parsing_confidence']:.2f}"),
                sanitize_csv_cell("" if row["experience_years"] is None else row["experience_years"]),
                sanitize_csv_cell(row["location"] or ""),
                sanitize_csv_cell(row["date"]),
            ]
        )

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="hiresense_candidates.csv"'},
    )


@router.get("/compare")
def compare_candidates(
    app_a: int = Query(...),
    app_b: int = Query(...),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Compare two candidate applications for the same job with ranking explanation."""
    if app_a == app_b:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Select two distinct candidate applications to compare.",
        )

    apps = (
        db.query(Application)
        .options(
            joinedload(Application.candidate),
            joinedload(Application.job),
            joinedload(Application.screening_records),
        )
        .filter(Application.id.in_([app_a, app_b]))
        .all()
    )
    by_id = {a.id: a for a in apps}
    first = by_id.get(app_a)
    second = by_id.get(app_b)

    if first is None or second is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or both selected applications were not found.",
        )

    if first.job_id != second.job_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Side-by-side comparison requires two candidates applying for the same job.",
        )

    job_apps = (
        db.query(Application)
        .options(
            joinedload(Application.candidate),
            joinedload(Application.screening_records),
        )
        .filter(Application.job_id == first.job_id)
        .all()
    )
    rankings = compute_job_rankings(job_apps)
    rank_info_a = rankings[first.id]
    rank_info_b = rankings[second.id]

    explanation, different_versions, disclosure = build_comparison_explanation(
        first, second, rank_info_a, rank_info_b
    )

    def serialize_side(app: Application, rank_info: dict) -> dict:
        latest = app.screening_records[0] if app.screening_records else None
        return {
            "application_id": app.id,
            "application_code": app.application_code,
            "candidate_code": app.candidate.candidate_code,
            "name": app.candidate.full_name,
            "initials": _initials(app.candidate.full_name),
            "email": app.candidate.email,
            "location": app.parsed_location or app.candidate.location,
            "experience_years": get_application_experience_years(app),
            "skills": app.parsed_skills or app.candidate.skills or [],
            "parsing_confidence": app.parsing_confidence,
            "score": app.current_score,
            "status": app.current_status,
            "status_type": app.current_status_type,
            "rank": rank_info["rank"],
            "rank_display": rank_info["rank_display"],
            "is_ranked": rank_info["is_ranked"],
            "is_tied": rank_info["is_tied"],
            "tie_note": rank_info["tie_note"],
            "criteria_version": app.current_criteria_version,
            "threshold_used": latest.threshold_used if latest else None,
            "experience_band_label": latest.experience_band_label if latest else None,
            "matched_skills": latest.matched_skills if latest else [],
            "missing_skills": latest.missing_skills if latest else [],
            "location_matched": latest.location_matched if latest else None,
            "remote_eligible_used": latest.remote_eligible_used if latest else app.job.remote_eligible,
            "explanation": latest.explanation if latest else "",
        }

    return {
        "job_id": first.job_id,
        "job_code": first.job.job_code,
        "job_title": first.job.title,
        "job_location": first.job.location,
        "remote_eligible": first.job.remote_eligible,
        "candidate_a": serialize_side(first, rank_info_a),
        "candidate_b": serialize_side(second, rank_info_b),
        "ranking_explanation": explanation,
        "different_criteria_versions": different_versions,
        "version_disclosure": disclosure,
    }


@router.get("/{application_id}")
def get_candidate_profile(
    application_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Fetch complete explainable candidate profile, resume preview, and screening history."""
    app = (
        db.query(Application)
        .options(
            joinedload(Application.candidate).joinedload(Candidate.applications).joinedload(Application.job),
            joinedload(Application.job),
            joinedload(Application.screening_records),
            joinedload(Application.manual_reviews),
        )
        .filter(Application.id == application_id)
        .first()
    )
    if app is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Candidate application {application_id} was not found.",
        )

    job_apps = (
        db.query(Application)
        .options(
            joinedload(Application.candidate),
            joinedload(Application.screening_records),
        )
        .filter(Application.job_id == app.job_id)
        .all()
    )
    rankings = compute_job_rankings(job_apps)
    rank_info = rankings.get(
        app.id,
        {
            "rank": None,
            "rank_display": "Not Ranked",
            "is_ranked": False,
            "total_in_job": 1,
            "total_ranked_in_job": 0,
            "is_tied": False,
            "tie_note": None,
        },
    )

    latest_screening = app.screening_records[0] if app.screening_records else None
    cand = app.candidate
    job = app.job

    other_applications = [
        {
            "id": sibling.id,
            "application_code": sibling.application_code,
            "job_code": sibling.job.job_code if sibling.job else "—",
            "job_title": sibling.job.title if sibling.job else "—",
            "status": sibling.current_status,
            "status_type": sibling.current_status_type,
            "score": sibling.current_score,
        }
        for sibling in sorted(cand.applications, key=lambda x: x.applied_at, reverse=True)
        if sibling.id != app.id
    ]

    return {
        "id": app.id,
        "application_code": app.application_code,
        "intake_source": app.intake_source,
        "applied_at": to_utc_iso(app.applied_at),
        "date": app.applied_at.strftime("%d %b %Y"),
        "candidate": {
            "id": cand.id,
            "candidate_code": cand.candidate_code,
            "full_name": app.submitted_name or app.parsed_name or cand.full_name,
            "initials": _initials(app.submitted_name or app.parsed_name or cand.full_name),
            "email": app.submitted_email or app.parsed_email or cand.email,
            "phone": app.submitted_phone or app.parsed_phone or cand.phone,
            "location": app.parsed_location or cand.location,
            "skills": app.parsed_skills if app.parsed_skills else (cand.skills or []),
            "experience_years": get_application_experience_years(app),
            "total_applications_count": len(cand.applications),
        },
        "submitted_details": (
            {
                "full_name": app.submitted_name,
                "email": app.submitted_email,
                "phone": app.submitted_phone,
                "parsed_name": app.parsed_name,
                "parsed_email": app.parsed_email,
                "parsed_phone": app.parsed_phone,
                "discrepancies": app.discrepancy_notes or [],
            }
            if app.intake_source == "careers_portal" or (app.discrepancy_notes or [])
            else None
        ),
        "other_applications": other_applications,
        "job": {
            "id": job.id,
            "job_code": job.job_code,
            "title": job.title,
            "department": job.department,
            "location": job.location,
            "remote_eligible": job.remote_eligible,
            "status": job.status,
            "current_version": job.current_version,
        },
        "resume": {
            "original_filename": app.original_filename,
            "file_type": app.file_type,
            "file_size_bytes": app.file_size_bytes,
            "extracted_text": app.extracted_text,
            "parsing_confidence": (
                app.original_parsing_confidence
                if app.original_parsing_confidence is not None
                else app.parsing_confidence
            ),
            "parsing_status": app.original_parsing_status or app.parsing_status,
            "manual_verified": bool(app.manual_verified),
            "parsing_reasons": app.parsing_reasons or [],
        },
        "screening": {
            "status": app.current_status,
            "status_type": app.current_status_type,
            "score": app.current_score,
            "criteria_version": app.current_criteria_version,
            "threshold_used": latest_screening.threshold_used if latest_screening else None,
            "matched_skills": latest_screening.matched_skills if latest_screening else [],
            "missing_skills": latest_screening.missing_skills if latest_screening else [],
            "experience_band_label": latest_screening.experience_band_label if latest_screening else None,
            "location_matched": latest_screening.location_matched if latest_screening else None,
            "remote_eligible_used": (
                latest_screening.remote_eligible_used if latest_screening else job.remote_eligible
            ),
            "explanation": latest_screening.explanation if latest_screening else "",
            "rank": rank_info["rank"],
            "rank_display": rank_info["rank_display"],
            "is_ranked": rank_info["is_ranked"],
            "total_in_job": rank_info["total_in_job"],
            "total_ranked_in_job": rank_info["total_ranked_in_job"],
            "is_tied": rank_info["is_tied"],
            "tie_note": rank_info["tie_note"],
        },
        "screening_history": [
            {
                "id": rec.id,
                "criteria_version": rec.criteria_version_number,
                "score": rec.score,
                "threshold_used": rec.threshold_used,
                "decision": rec.decision,
                "decision_type": rec.decision_type,
                "matched_skills": rec.matched_skills or [],
                "missing_skills": rec.missing_skills or [],
                "experience_band_label": rec.experience_band_label,
                "location_matched": rec.location_matched,
                "remote_eligible_used": rec.remote_eligible_used,
                "explanation": rec.explanation,
                "trigger_source": rec.trigger_source,
                "triggered_by": rec.triggered_by,
                "created_at": to_utc_iso(rec.created_at),
            }
            for rec in app.screening_records
        ],
        "manual_reviews": [
            {
                "id": mr.id,
                "reviewer_name": mr.reviewer_name,
                "reviewer_email": mr.reviewer_email,
                "reviewer_notes": mr.reviewer_notes,
                "original_values": mr.original_values,
                "corrected_values": mr.corrected_values,
                "new_decision": mr.new_decision,
                "new_score": mr.new_score,
                "created_at": to_utc_iso(mr.created_at),
            }
            for mr in app.manual_reviews
        ],
    }
