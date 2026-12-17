import hashlib
import re
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.core.config import UPLOAD_DIR
from app.models.candidate import (
    Application,
    Candidate,
    ManualReviewRecord,
    ScreeningRecord,
)
from app.models.intake import IntakeStagedResume
from app.models.job import Job
from app.services.audit_service import record_audit_event
from app.services.resume_parser import (
    MAX_FILE_SIZE_BYTES,
    SUPPORTED_EXTENSIONS,
    ParsedResumeResult,
    parse_resume_bytes,
)
from app.services.role_matching_service import match_resume_to_role
from app.services.screening_engine import evaluate_application


def _next_candidate_code(db: Session) -> str:
    existing_codes = {row[0] for row in db.query(Candidate.candidate_code).all()}
    num = 500
    while f"HS-{num:04d}" in existing_codes:
        num += 1
    return f"HS-{num:04d}"


def _next_application_code(db: Session) -> str:
    max_id = db.query(func.max(Application.id)).scalar() or 0
    num = max_id + 1
    while db.query(Application.id).filter(Application.application_code == f"APP-{num:04d}").first():
        num += 1
    return f"APP-{num:04d}"


def _next_intake_code(db: Session) -> str:
    max_id = db.query(func.max(IntakeStagedResume.id)).scalar() or 0
    num = max_id + 1
    while db.query(IntakeStagedResume.id).filter(IntakeStagedResume.intake_code == f"INT-{num:04d}").first():
        num += 1
    return f"INT-{num:04d}"


def sanitize_filename(filename: str) -> str:
    base = filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    return re.sub(r"[^A-Za-z0-9._-]", "_", base) or "resume.txt"


def sync_job_application_count(db: Session, job: Job) -> None:
    job.application_count = (
        db.query(Application.id).filter(Application.job_id == job.id).count()
    )


def check_duplicate_for_job(
    db: Session,
    *,
    job_id: int,
    file_hash: str,
    candidate_email: str | None,
) -> Application | None:
    """Detect duplicate application for the same job by SHA-256 file hash or normalized email."""
    by_hash = (
        db.query(Application)
        .options(joinedload(Application.candidate))
        .filter(Application.job_id == job_id, Application.file_hash == file_hash)
        .first()
    )
    if by_hash is not None:
        return by_hash

    if candidate_email and candidate_email.strip():
        normalized_email = candidate_email.strip().lower()
        by_email = (
            db.query(Application)
            .options(joinedload(Application.candidate))
            .join(Candidate)
            .filter(
                Application.job_id == job_id,
                func.lower(Candidate.email) == normalized_email,
            )
            .first()
        )
        if by_email is not None:
            return by_email

        by_submitted = (
            db.query(Application)
            .options(joinedload(Application.candidate))
            .filter(
                Application.job_id == job_id,
                func.lower(Application.submitted_email) == normalized_email,
            )
            .first()
        )
        if by_submitted is not None:
            return by_submitted

    return None


def detect_portal_discrepancies(
    *,
    submitted_name: str,
    submitted_email: str,
    parsed: ParsedResumeResult,
) -> list[str]:
    """Compare portal-submitted identity details against extracted resume details."""
    discrepancies: list[str] = []
    norm_sub_email = submitted_email.strip().lower()
    if parsed.email and parsed.email.strip().lower() != norm_sub_email:
        discrepancies.append(
            f"Material email discrepancy: portal form '{submitted_email}' differs from resume '{parsed.email}'."
        )

    if parsed.full_name:
        sub_tokens = {t.lower() for t in submitted_name.split() if len(t) > 1}
        parsed_tokens = {t.lower() for t in parsed.full_name.split() if len(t) > 1}
        if sub_tokens and parsed_tokens and not (sub_tokens & parsed_tokens):
            discrepancies.append(
                f"Material name discrepancy: portal form '{submitted_name}' differs from resume '{parsed.full_name}'."
            )
    return discrepancies


def finalize_application_from_parsed(
    db: Session,
    *,
    job: Job,
    original_filename: str,
    stored_filename: str,
    file_type: str,
    file_size_bytes: int,
    file_hash: str,
    parsed: ParsedResumeResult,
    actor_name: str,
    intake_source: str,
    submitted_name: str | None = None,
    submitted_email: str | None = None,
    submitted_phone: str | None = None,
    discrepancy_notes: list[str] | None = None,
) -> tuple[Application, ScreeningRecord]:
    """
    Shared application creation + screening pipeline used by:
      1. Job-specific upload
      2. Smart bulk intake resolution
      3. Public candidate portal submissions
    """
    if job.status != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Job {job.job_code} ({job.title}) is closed and cannot receive applications.",
        )
    if not job.criteria_versions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Job {job.job_code} has no screening criteria configured.",
        )

    active_criteria = max(job.criteria_versions, key=lambda v: v.version_number)
    now = datetime.now(timezone.utc)

    identity_email = (submitted_email or parsed.email or "").strip().lower() or None
    identity_name = (submitted_name or parsed.full_name or "").strip() or f"Unverified ({original_filename})"
    identity_phone = (submitted_phone or parsed.phone or "").strip() or None

    candidate = None
    if identity_email:
        candidate = (
            db.query(Candidate)
            .filter(func.lower(Candidate.email) == identity_email)
            .first()
        )

    if candidate is None:
        candidate = Candidate(
            candidate_code=_next_candidate_code(db),
            full_name=identity_name,
            email=identity_email,
            phone=identity_phone,
            location=parsed.location,
            skills=parsed.skills,
            experience_years=parsed.experience_years,
            created_at=now,
            updated_at=now,
        )
        db.add(candidate)
        db.flush()
    else:
        # Preserve existing identity while enriching any missing profile fields
        if candidate.full_name.startswith("Unverified (") and not identity_name.startswith("Unverified ("):
            candidate.full_name = identity_name
        candidate.phone = candidate.phone or identity_phone
        candidate.location = candidate.location or parsed.location
        if not candidate.skills and parsed.skills:
            candidate.skills = parsed.skills
        if candidate.experience_years is None and parsed.experience_years is not None:
            candidate.experience_years = parsed.experience_years
        candidate.updated_at = now

    discrepancies = list(discrepancy_notes or [])
    if discrepancies:
        # Material conflict between candidate form and resume -> route safely to Manual review
        outcome_decision = "Manual review"
        outcome_type = "review"
        outcome_score = None
        outcome_matched: list[str] = []
        outcome_missing: list[str] = []
        outcome_band = None
        outcome_loc_matched = None
        criteria_remote = getattr(active_criteria, "remote_eligible", None)
        outcome_remote_used = (
            bool(job.remote_eligible) if criteria_remote is None else bool(criteria_remote)
        )
        outcome_explanation = (
            "Routed to manual verification because portal submission details conflict with "
            f"extracted resume information: {'; '.join(discrepancies)}"
        )
        combined_reasons = list(parsed.parsing_reasons or []) + discrepancies
    else:
        outcome = evaluate_application(
            parsing_status=parsed.parsing_status,
            parsing_confidence=parsed.parsing_confidence,
            parsing_reasons=parsed.parsing_reasons,
            skills=parsed.skills,
            experience_years=parsed.experience_years,
            location=parsed.location,
            job=job,
            criteria=active_criteria,
        )
        outcome_decision = outcome.decision
        outcome_type = outcome.decision_type
        outcome_score = outcome.score
        outcome_matched = outcome.matched_skills
        outcome_missing = outcome.missing_skills
        outcome_band = outcome.experience_band_label
        outcome_loc_matched = outcome.location_matched
        outcome_remote_used = outcome.remote_eligible_used
        outcome_explanation = outcome.explanation
        combined_reasons = list(parsed.parsing_reasons or [])

    application = Application(
        application_code=_next_application_code(db),
        candidate_id=candidate.id,
        job_id=job.id,
        original_filename=original_filename,
        stored_filename=stored_filename,
        file_type=file_type,
        file_size_bytes=file_size_bytes,
        file_hash=file_hash,
        extracted_text=parsed.extracted_text,
        parsed_name=parsed.full_name,
        parsed_email=parsed.email,
        parsed_phone=parsed.phone,
        parsed_skills=parsed.skills,
        parsed_experience_years=parsed.experience_years,
        parsed_location=parsed.location,
        submitted_name=submitted_name,
        submitted_email=submitted_email.strip().lower() if submitted_email else None,
        submitted_phone=submitted_phone,
        intake_source=intake_source,
        discrepancy_notes=discrepancies,
        parsing_confidence=parsed.parsing_confidence,
        parsing_status=parsed.parsing_status,
        original_parsing_confidence=parsed.parsing_confidence,
        original_parsing_status=parsed.parsing_status,
        manual_verified=False,
        parsing_reasons=combined_reasons,
        current_status=outcome_decision,
        current_status_type=outcome_type,
        current_score=outcome_score,
        current_criteria_version=active_criteria.version_number,
        is_seed=False,
        applied_at=now,
        updated_at=now,
    )
    db.add(application)
    db.flush()

    screening_record = ScreeningRecord(
        application_id=application.id,
        job_id=job.id,
        criteria_version_id=active_criteria.id,
        criteria_version_number=active_criteria.version_number,
        score=outcome_score,
        threshold_used=active_criteria.screening_threshold,
        decision=outcome_decision,
        decision_type=outcome_type,
        matched_skills=outcome_matched,
        missing_skills=outcome_missing,
        experience_years_used=parsed.experience_years,
        experience_band_label=outcome_band,
        location_matched=outcome_loc_matched,
        remote_eligible_used=outcome_remote_used,
        explanation=outcome_explanation,
        trigger_source=intake_source,
        triggered_by=actor_name,
        created_at=now,
    )
    db.add(screening_record)
    db.flush()

    if parsed.parsing_status == "failed":
        record_audit_event(
            db,
            event_type="parsing_failed",
            application_id=application.id,
            candidate_code=candidate.candidate_code,
            job_id=job.id,
            job_code=job.job_code,
            criteria_version=active_criteria.version_number,
            decision=outcome_decision,
            actor="Resume Parser",
            description=(
                f"Parsing failed for '{original_filename}' ({'; '.join(parsed.parsing_reasons)}); "
                "routed to manual review."
            ),
        )
    elif parsed.parsing_confidence < 0.6 and not discrepancies:
        record_audit_event(
            db,
            event_type="parsing_low_confidence",
            application_id=application.id,
            candidate_code=candidate.candidate_code,
            job_id=job.id,
            job_code=job.job_code,
            criteria_version=active_criteria.version_number,
            decision=outcome_decision,
            actor="Resume Parser",
            description=(
                f"Parsing confidence {parsed.parsing_confidence:.2f} below 0.60 cutoff "
                f"for '{original_filename}'; routed to manual review."
            ),
        )
    else:
        record_audit_event(
            db,
            event_type="screening_completed",
            application_id=application.id,
            candidate_code=candidate.candidate_code,
            job_id=job.id,
            job_code=job.job_code,
            criteria_version=active_criteria.version_number,
            decision=outcome_decision,
            actor="Screening Engine",
            description=outcome_explanation,
        )

    sync_job_application_count(db, job)
    return application, screening_record


async def process_bulk_uploads(
    db: Session,
    job_id: int,
    files: list[UploadFile],
    actor_name: str,
) -> dict:
    """Process job-specific single or bulk resume uploads."""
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
    if job.status != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot upload applications to closed job {job.job_code}. Reopen it first.",
        )
    if not job.criteria_versions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Job {job.job_code} has no screening criteria configured.",
        )

    active_criteria = max(job.criteria_versions, key=lambda v: v.version_number)
    results: list[dict] = []

    for upload in files:
        raw_name = upload.filename or "resume"
        safe_name = sanitize_filename(raw_name)
        ext = safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""

        if ext not in SUPPORTED_EXTENSIONS:
            results.append(
                {
                    "filename": raw_name,
                    "status": "error",
                    "message": "Unsupported file type. Upload PDF, DOCX, or TXT files only.",
                }
            )
            continue

        content = await upload.read()
        if len(content) == 0:
            results.append(
                {
                    "filename": raw_name,
                    "status": "error",
                    "message": "File is empty (0 bytes).",
                }
            )
            continue

        if len(content) > MAX_FILE_SIZE_BYTES:
            results.append(
                {
                    "filename": raw_name,
                    "status": "error",
                    "message": "File exceeds the 5 MB upload limit.",
                }
            )
            continue

        file_hash = hashlib.sha256(content).hexdigest()
        parsed = parse_resume_bytes(
            content,
            ext,
            extra_known_skills=active_criteria.mandatory_skills,
        )

        duplicate = check_duplicate_for_job(
            db,
            job_id=job.id,
            file_hash=file_hash,
            candidate_email=parsed.email,
        )
        if duplicate is not None:
            record_audit_event(
                db,
                event_type="duplicate_blocked",
                application_id=duplicate.id,
                candidate_code=duplicate.candidate.candidate_code,
                job_id=job.id,
                job_code=job.job_code,
                criteria_version=active_criteria.version_number,
                actor=actor_name,
                description=(
                    f"Blocked duplicate application '{raw_name}' for {job.job_code} "
                    f"(existing {duplicate.application_code})."
                ),
            )
            db.commit()
            results.append(
                {
                    "filename": raw_name,
                    "status": "duplicate",
                    "message": (
                        f"Duplicate application detected for {job.job_code} "
                        f"(already submitted as {duplicate.application_code})."
                    ),
                    "application_id": duplicate.id,
                }
            )
            continue

        stored_filename = f"{uuid.uuid4().hex[:12]}_{safe_name}"
        (UPLOAD_DIR / stored_filename).write_bytes(content)

        application, screening_record = finalize_application_from_parsed(
            db,
            job=job,
            original_filename=raw_name,
            stored_filename=stored_filename,
            file_type=ext,
            file_size_bytes=len(content),
            file_hash=file_hash,
            parsed=parsed,
            actor_name=actor_name,
            intake_source="job_upload",
        )

        record_audit_event(
            db,
            event_type="resume_uploaded",
            application_id=application.id,
            candidate_code=application.candidate.candidate_code,
            job_id=job.id,
            job_code=job.job_code,
            criteria_version=active_criteria.version_number,
            actor=actor_name,
            description=f"Uploaded resume '{raw_name}' ({ext.upper()}) for {job.job_code} ({job.title}).",
        )

        db.commit()
        results.append(
            {
                "filename": raw_name,
                "status": "processed",
                "application_id": application.id,
                "application_code": application.application_code,
                "candidate_code": application.candidate.candidate_code,
                "candidate_name": application.candidate.full_name,
                "parsing_confidence": application.parsing_confidence,
                "parsing_status": application.parsing_status,
                "decision": screening_record.decision,
                "decision_type": screening_record.decision_type,
                "score": screening_record.score,
                "explanation": screening_record.explanation,
            }
        )

    return {
        "job_id": job.id,
        "job_code": job.job_code,
        "job_title": job.title,
        "criteria_version": active_criteria.version_number,
        "results": results,
    }


async def process_smart_bulk_uploads(
    db: Session,
    files: list[UploadFile],
    actor_name: str,
) -> dict:
    """
    Smart bulk intake: parses resumes without preselecting a job, runs role matching,
    persists staging records in SQLite, auto-screens ONLY unambiguous explicit matches,
    and queues uncertain/unassigned items for recruiter confirmation.
    """
    all_jobs = (
        db.query(Job)
        .options(joinedload(Job.criteria_versions))
        .order_by(Job.id.asc())
        .all()
    )
    active_jobs = [j for j in all_jobs if j.status == "active"]
    if not active_jobs:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active job openings are available for smart intake.",
        )

    all_active_skills = []
    for job in active_jobs:
        if job.criteria_versions:
            latest = max(job.criteria_versions, key=lambda v: v.version_number)
            all_active_skills.extend(latest.mandatory_skills or [])

    batch_id = uuid.uuid4().hex[:12]
    jobs_by_id = {j.id: j for j in all_jobs}
    results: list[dict] = []

    for upload in files:
        raw_name = upload.filename or "resume"
        safe_name = sanitize_filename(raw_name)
        ext = safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""

        if ext not in SUPPORTED_EXTENSIONS:
            results.append(
                {
                    "filename": raw_name,
                    "status": "error",
                    "message": "Unsupported file type. Upload PDF, DOCX, or TXT files only.",
                }
            )
            continue

        content = await upload.read()
        if len(content) == 0:
            results.append(
                {
                    "filename": raw_name,
                    "status": "error",
                    "message": "File is empty (0 bytes).",
                }
            )
            continue

        if len(content) > MAX_FILE_SIZE_BYTES:
            results.append(
                {
                    "filename": raw_name,
                    "status": "error",
                    "message": "File exceeds the 5 MB upload limit.",
                }
            )
            continue

        file_hash = hashlib.sha256(content).hexdigest()
        stored_filename = f"{uuid.uuid4().hex[:12]}_{safe_name}"
        (UPLOAD_DIR / stored_filename).write_bytes(content)

        parsed = parse_resume_bytes(content, ext, extra_known_skills=all_active_skills)
        role_match = match_resume_to_role(
            extracted_text=parsed.extracted_text,
            extracted_skills=parsed.skills,
            parsing_status=parsed.parsing_status,
            all_jobs=all_jobs,
        )

        staged = IntakeStagedResume(
            intake_code=_next_intake_code(db),
            batch_id=batch_id,
            original_filename=raw_name,
            stored_filename=stored_filename,
            file_type=ext,
            file_size_bytes=len(content),
            file_hash=file_hash,
            extracted_text=parsed.extracted_text,
            parsed_name=parsed.full_name,
            parsed_email=parsed.email,
            parsed_phone=parsed.phone,
            parsed_skills=parsed.skills,
            parsed_experience_years=parsed.experience_years,
            parsed_location=parsed.location,
            parsing_confidence=parsed.parsing_confidence,
            parsing_status=parsed.parsing_status,
            parsing_reasons=parsed.parsing_reasons,
            declared_role=role_match.declared_role,
            suggested_job_id=role_match.suggested_job_id,
            assigned_job_id=role_match.assigned_job_id,
            assignment_status=role_match.assignment_status,
            role_match_confidence=role_match.role_match_confidence,
            role_match_evidence=role_match.evidence,
            resolution_state="pending",
            uploaded_by=actor_name,
        )
        db.add(staged)
        db.flush()

        record_audit_event(
            db,
            event_type="smart_intake_uploaded",
            job_id=role_match.assigned_job_id or role_match.suggested_job_id,
            job_code=(
                jobs_by_id[role_match.assigned_job_id].job_code
                if role_match.assigned_job_id in jobs_by_id
                else (
                    jobs_by_id[role_match.suggested_job_id].job_code
                    if role_match.suggested_job_id in jobs_by_id
                    else None
                )
            ),
            actor=actor_name,
            description=(
                f"Smart intake {staged.intake_code} staged '{raw_name}' "
                f"({role_match.assignment_status}): {role_match.evidence}"
            ),
        )

        if role_match.assignment_status == "Explicit Match":
            record_audit_event(
                db,
                event_type="explicit_role_detected",
                job_id=role_match.assigned_job_id,
                job_code=jobs_by_id[role_match.assigned_job_id].job_code,
                actor="Role Matcher",
                description=role_match.evidence,
            )
        elif role_match.assignment_status == "Suggested Match":
            record_audit_event(
                db,
                event_type="suggested_role_matched",
                job_id=role_match.suggested_job_id,
                job_code=jobs_by_id[role_match.suggested_job_id].job_code,
                actor="Role Matcher",
                description=role_match.evidence,
            )

        if role_match.auto_resolved and role_match.assigned_job_id is not None:
            target_job = jobs_by_id[role_match.assigned_job_id]
            duplicate = check_duplicate_for_job(
                db,
                job_id=target_job.id,
                file_hash=file_hash,
                candidate_email=parsed.email,
            )
            if duplicate is not None:
                staged.resolution_state = "duplicate"
                staged.assignment_status = "Duplicate"
                record_audit_event(
                    db,
                    event_type="duplicate_blocked",
                    application_id=duplicate.id,
                    candidate_code=duplicate.candidate.candidate_code,
                    job_id=target_job.id,
                    job_code=target_job.job_code,
                    actor=actor_name,
                    description=(
                        f"Smart intake {staged.intake_code} blocked duplicate submission for "
                        f"{target_job.job_code} (matches {duplicate.application_code})."
                    ),
                )
                db.commit()
                results.append(
                    {
                        "intake_id": staged.id,
                        "intake_code": staged.intake_code,
                        "filename": raw_name,
                        "status": "duplicate",
                        "assignment_status": "Duplicate",
                        "message": f"Duplicate application for {target_job.job_code} ({duplicate.application_code}).",
                    }
                )
                continue

            application, screening_record = finalize_application_from_parsed(
                db,
                job=target_job,
                original_filename=raw_name,
                stored_filename=stored_filename,
                file_type=ext,
                file_size_bytes=len(content),
                file_hash=file_hash,
                parsed=parsed,
                actor_name=actor_name,
                intake_source="smart_intake",
            )
            staged.resolution_state = "resolved"
            staged.application_id = application.id
            db.commit()
            results.append(
                {
                    "intake_id": staged.id,
                    "intake_code": staged.intake_code,
                    "filename": raw_name,
                    "status": "screened",
                    "assignment_status": "Explicit Match",
                    "application_id": application.id,
                    "application_code": application.application_code,
                    "candidate_code": application.candidate.candidate_code,
                    "job_code": target_job.job_code,
                    "decision": screening_record.decision,
                    "score": screening_record.score,
                }
            )
        else:
            # Keep pending in SQLite without screening until recruiter assigns/confirms
            db.commit()
            results.append(
                {
                    "intake_id": staged.id,
                    "intake_code": staged.intake_code,
                    "filename": raw_name,
                    "status": "pending_assignment",
                    "assignment_status": staged.assignment_status,
                    "declared_role": staged.declared_role,
                    "suggested_job_id": staged.suggested_job_id,
                    "parsing_confidence": staged.parsing_confidence,
                    "role_match_confidence": staged.role_match_confidence,
                    "evidence": staged.role_match_evidence,
                }
            )

    return {"batch_id": batch_id, "results": results}


def confirm_staged_intake_item(
    db: Session,
    *,
    intake_id: int,
    job_id: int,
    actor_name: str,
) -> dict:
    """Assign/confirm a staged resume to an active job opening and execute screening."""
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
            detail=f"Intake item {staged.intake_code} is already {staged.resolution_state}.",
        )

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
    if job.status != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot assign resume to closed job {job.job_code}.",
        )

    # Re-parse with target job's mandatory skills so custom role skills are captured accurately
    file_path = UPLOAD_DIR / staged.stored_filename
    active_criteria = max(job.criteria_versions, key=lambda v: v.version_number)
    if file_path.exists():
        parsed = parse_resume_bytes(
            file_path.read_bytes(),
            staged.file_type,
            extra_known_skills=active_criteria.mandatory_skills,
        )
    else:
        parsed = ParsedResumeResult(
            extracted_text=staged.extracted_text,
            full_name=staged.parsed_name,
            email=staged.parsed_email,
            phone=staged.parsed_phone,
            skills=list(staged.parsed_skills or []),
            experience_years=staged.parsed_experience_years,
            location=staged.parsed_location,
            parsing_confidence=staged.parsing_confidence,
            parsing_status=staged.parsing_status,
            parsing_reasons=list(staged.parsing_reasons or []),
        )

    duplicate = check_duplicate_for_job(
        db,
        job_id=job.id,
        file_hash=staged.file_hash,
        candidate_email=parsed.email,
    )
    if duplicate is not None:
        staged.resolution_state = "duplicate"
        staged.assigned_job_id = job.id
        staged.assignment_status = "Duplicate"
        record_audit_event(
            db,
            event_type="duplicate_blocked",
            application_id=duplicate.id,
            candidate_code=duplicate.candidate.candidate_code,
            job_id=job.id,
            job_code=job.job_code,
            actor=actor_name,
            description=(
                f"Blocked duplicate assignment of {staged.intake_code} to {job.job_code} "
                f"(matches {duplicate.application_code})."
            ),
        )
        db.commit()
        return {
            "intake_id": staged.id,
            "intake_code": staged.intake_code,
            "status": "duplicate",
            "message": f"Duplicate application for {job.job_code} ({duplicate.application_code}).",
        }

    is_correction = staged.suggested_job_id is not None and staged.suggested_job_id != job.id
    event_type = "assignment_corrected" if is_correction else "manual_job_assignment"
    record_audit_event(
        db,
        event_type=event_type,
        job_id=job.id,
        job_code=job.job_code,
        criteria_version=active_criteria.version_number,
        actor=actor_name,
        description=(
            f"Recruiter {'corrected' if is_correction else 'confirmed'} assignment of "
            f"{staged.intake_code} ({staged.original_filename}) to {job.job_code} ({job.title})."
        ),
    )

    application, screening_record = finalize_application_from_parsed(
        db,
        job=job,
        original_filename=staged.original_filename,
        stored_filename=staged.stored_filename,
        file_type=staged.file_type,
        file_size_bytes=staged.file_size_bytes,
        file_hash=staged.file_hash,
        parsed=parsed,
        actor_name=actor_name,
        intake_source="smart_intake",
    )

    staged.assigned_job_id = job.id
    staged.assignment_status = "Confirmed"
    staged.resolution_state = "resolved"
    staged.application_id = application.id
    db.commit()

    return {
        "intake_id": staged.id,
        "intake_code": staged.intake_code,
        "status": "screened",
        "application_id": application.id,
        "application_code": application.application_code,
        "candidate_code": application.candidate.candidate_code,
        "job_code": job.job_code,
        "decision": screening_record.decision,
        "decision_type": screening_record.decision_type,
        "score": screening_record.score,
        "explanation": screening_record.explanation,
    }


def verify_and_rescreen_application(
    db: Session,
    *,
    application_id: int,
    full_name: str,
    email: str | None,
    phone: str | None,
    location: str | None,
    skills: list[str],
    experience_years: float,
    reviewer_notes: str,
    reviewer_name: str,
    reviewer_email: str,
) -> Application:
    app = (
        db.query(Application)
        .options(
            joinedload(Application.candidate),
            joinedload(Application.job).joinedload(Job.criteria_versions),
            joinedload(Application.screening_records),
            joinedload(Application.manual_reviews),
        )
        .filter(Application.id == application_id)
        .first()
    )
    if app is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Application {application_id} was not found.",
        )

    job = app.job
    if not job or not job.criteria_versions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Associated job opening has no screening criteria configured.",
        )

    active_criteria = max(job.criteria_versions, key=lambda v: v.version_number)
    now = datetime.now(timezone.utc)

    original_values = {
        "full_name": app.submitted_name or app.parsed_name or app.candidate.full_name,
        "email": app.submitted_email or app.parsed_email,
        "phone": app.submitted_phone or app.parsed_phone,
        "location": app.parsed_location,
        "skills": list(app.parsed_skills or []),
        "experience_years": app.parsed_experience_years,
        "parsing_confidence": app.parsing_confidence,
    }

    cleaned_skills = []
    seen = set()
    for s in skills:
        trimmed = s.strip()
        if trimmed and trimmed.lower() not in seen:
            seen.add(trimmed.lower())
            cleaned_skills.append(trimmed)

    corrected_values = {
        "full_name": full_name.strip(),
        "email": email.strip().lower() if email and email.strip() else None,
        "phone": phone.strip() if phone and phone.strip() else None,
        "location": location.strip() if location and location.strip() else None,
        "skills": cleaned_skills,
        "experience_years": float(experience_years),
    }

    # Preserve the automated parser's original values when absent so manual
    # verification never inflates automated parsing reliability metrics.
    if app.original_parsing_confidence is None:
        app.original_parsing_confidence = app.parsing_confidence
    if app.original_parsing_status is None:
        app.original_parsing_status = app.parsing_status

    app.candidate.full_name = corrected_values["full_name"]
    app.candidate.email = corrected_values["email"] or app.candidate.email
    app.candidate.phone = corrected_values["phone"]
    app.candidate.location = corrected_values["location"]
    app.candidate.skills = corrected_values["skills"]
    # Update shared candidate experience only when unset or single-application so edits
    # on one application never overwrite sibling application history.
    has_sibling_apps = (
        db.query(Application.id)
        .filter(Application.candidate_id == app.candidate_id, Application.id != app.id)
        .first()
        is not None
    )
    if app.candidate.experience_years is None or not has_sibling_apps:
        app.candidate.experience_years = corrected_values["experience_years"]
    app.candidate.updated_at = now

    app.parsed_name = corrected_values["full_name"]
    app.parsed_email = corrected_values["email"]
    app.parsed_phone = corrected_values["phone"]
    app.parsed_location = corrected_values["location"]
    app.parsed_skills = corrected_values["skills"]
    app.parsed_experience_years = corrected_values["experience_years"]
    app.discrepancy_notes = []
    # Keep parsing_confidence / parsing_status untouched at original parser outputs;
    # mark human verification separately for audit and reliability reporting.
    app.manual_verified = True
    app.updated_at = now

    outcome = evaluate_application(
        parsing_status="verified",
        parsing_confidence=1.0,
        parsing_reasons=[],
        skills=corrected_values["skills"],
        experience_years=corrected_values["experience_years"],
        location=corrected_values["location"],
        job=job,
        criteria=active_criteria,
    )

    app.current_status = outcome.decision
    app.current_status_type = outcome.decision_type
    app.current_score = outcome.score
    app.current_criteria_version = active_criteria.version_number

    screening_record = ScreeningRecord(
        application_id=app.id,
        job_id=job.id,
        criteria_version_id=active_criteria.id,
        criteria_version_number=active_criteria.version_number,
        score=outcome.score,
        threshold_used=outcome.threshold_used,
        decision=outcome.decision,
        decision_type=outcome.decision_type,
        matched_skills=outcome.matched_skills,
        missing_skills=outcome.missing_skills,
        experience_years_used=outcome.experience_years_used,
        experience_band_label=outcome.experience_band_label,
        location_matched=outcome.location_matched,
        remote_eligible_used=outcome.remote_eligible_used,
        explanation=outcome.explanation,
        trigger_source="manual_rescreen",
        triggered_by=reviewer_name,
        created_at=now,
    )
    db.add(screening_record)
    db.flush()

    db.add(
        ManualReviewRecord(
            application_id=app.id,
            screening_record_id=screening_record.id,
            reviewer_name=reviewer_name,
            reviewer_email=reviewer_email,
            reviewer_notes=reviewer_notes.strip(),
            original_values=original_values,
            corrected_values=corrected_values,
            new_decision=outcome.decision,
            new_score=outcome.score,
            created_at=now,
        )
    )

    record_audit_event(
        db,
        event_type="manual_correction",
        application_id=app.id,
        candidate_code=app.candidate.candidate_code,
        job_id=job.id,
        job_code=job.job_code,
        criteria_version=active_criteria.version_number,
        actor=reviewer_name,
        description=(
            f"Manual parsing verification saved for {app.candidate.candidate_code} "
            f"({app.application_code}). Notes: {reviewer_notes.strip() or 'None'}."
        ),
    )
    record_audit_event(
        db,
        event_type="rescreened",
        application_id=app.id,
        candidate_code=app.candidate.candidate_code,
        job_id=job.id,
        job_code=job.job_code,
        criteria_version=active_criteria.version_number,
        decision=outcome.decision,
        actor="Screening Engine",
        description=f"Rescreened after manual review: {outcome.explanation}",
    )

    db.commit()
    db.refresh(app)
    return app
