from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, JSON, String, Text

from app.db.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class IntakeStagedResume(Base):
    """Persistent staging record for smart bulk uploads pending job assignment."""

    __tablename__ = "intake_staged_resumes"

    id = Column(Integer, primary_key=True, index=True)
    intake_code = Column(String(24), unique=True, index=True, nullable=False)
    batch_id = Column(String(40), index=True, nullable=False)

    original_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), nullable=False)
    file_type = Column(String(16), nullable=False)
    file_size_bytes = Column(Integer, nullable=False, default=0)
    file_hash = Column(String(64), nullable=False, index=True)

    extracted_text = Column(Text, nullable=False, default="")
    parsed_name = Column(String(160), nullable=True)
    parsed_email = Column(String(255), nullable=True)
    parsed_phone = Column(String(40), nullable=True)
    parsed_skills = Column(JSON, nullable=False, default=list)
    parsed_experience_years = Column(Float, nullable=True)
    parsed_location = Column(String(120), nullable=True)

    parsing_confidence = Column(Float, nullable=False, default=0.0)
    parsing_status = Column(String(32), nullable=False, default="parsed")
    parsing_reasons = Column(JSON, nullable=False, default=list)

    declared_role = Column(String(160), nullable=True)
    suggested_job_id = Column(
        Integer, ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True
    )
    assigned_job_id = Column(
        Integer, ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True
    )
    assignment_status = Column(String(32), nullable=False, default="Unassigned", index=True)
    role_match_confidence = Column(Float, nullable=False, default=0.0)
    role_match_evidence = Column(Text, nullable=False, default="")

    resolution_state = Column(String(24), nullable=False, default="pending", index=True)
    application_id = Column(
        Integer, ForeignKey("applications.id", ondelete="SET NULL"), nullable=True
    )
    uploaded_by = Column(String(120), nullable=False, default="Recruiter")

    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)
