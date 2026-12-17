from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.db.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Candidate(Base):
    """Unique applicant profile shared across one or more job applications."""

    __tablename__ = "candidates"

    id = Column(Integer, primary_key=True, index=True)
    candidate_code = Column(String(24), unique=True, index=True, nullable=False)
    full_name = Column(String(160), nullable=False)
    email = Column(String(255), nullable=True, index=True)
    phone = Column(String(40), nullable=True)
    location = Column(String(120), nullable=True)
    skills = Column(JSON, nullable=False, default=list)
    experience_years = Column(Float, nullable=True)
    # Explicitly declared synthetic audit metadata; never used in screening or ranking.
    audit_attributes = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)

    applications = relationship("Application", back_populates="candidate")


class Application(Base):
    """Submitted resume application linked to a candidate and a job opening."""

    __tablename__ = "applications"

    id = Column(Integer, primary_key=True, index=True)
    application_code = Column(String(24), unique=True, index=True, nullable=False)
    candidate_id = Column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id = Column(
        Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )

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

    # Candidate-submitted fields from the public careers portal (preserved alongside parsed data)
    submitted_name = Column(String(160), nullable=True)
    submitted_email = Column(String(255), nullable=True)
    submitted_phone = Column(String(40), nullable=True)
    intake_source = Column(String(32), nullable=False, default="job_upload")
    discrepancy_notes = Column(JSON, nullable=False, default=list)

    parsing_confidence = Column(Float, nullable=False, default=0.0)
    parsing_status = Column(String(32), nullable=False, default="parsed")
    # Preserve original automated parser metrics separately from manual review recovery.
    original_parsing_confidence = Column(Float, nullable=True)
    original_parsing_status = Column(String(32), nullable=True)
    manual_verified = Column(Boolean, nullable=False, default=False)
    parsing_reasons = Column(JSON, nullable=False, default=list)

    current_status = Column(String(32), nullable=False, index=True)
    current_status_type = Column(String(16), nullable=False)
    current_score = Column(Integer, nullable=True)
    current_criteria_version = Column(Integer, nullable=True)
    is_seed = Column(Boolean, nullable=False, default=False)

    applied_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)

    candidate = relationship("Candidate", back_populates="applications")
    job = relationship("Job")
    screening_records = relationship(
        "ScreeningRecord",
        back_populates="application",
        cascade="all, delete-orphan",
        order_by="ScreeningRecord.created_at.desc(), ScreeningRecord.id.desc()",
    )
    manual_reviews = relationship(
        "ManualReviewRecord",
        back_populates="application",
        cascade="all, delete-orphan",
        order_by="ManualReviewRecord.created_at.desc(), ManualReviewRecord.id.desc()",
    )


class ScreeningRecord(Base):
    """Immutable historical record of every screening or rescreening outcome."""

    __tablename__ = "screening_records"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(
        Integer, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id = Column(
        Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    criteria_version_id = Column(
        Integer, ForeignKey("job_criteria_versions.id", ondelete="SET NULL"), nullable=True
    )
    criteria_version_number = Column(Integer, nullable=False)

    score = Column(Integer, nullable=True)
    threshold_used = Column(Integer, nullable=False)
    decision = Column(String(32), nullable=False)
    decision_type = Column(String(16), nullable=False)

    matched_skills = Column(JSON, nullable=False, default=list)
    missing_skills = Column(JSON, nullable=False, default=list)
    experience_years_used = Column(Float, nullable=True)
    experience_band_label = Column(String(80), nullable=True)
    location_matched = Column(Boolean, nullable=True)
    remote_eligible_used = Column(Boolean, nullable=False, default=False)

    explanation = Column(Text, nullable=False)
    trigger_source = Column(String(32), nullable=False, default="initial_upload")
    triggered_by = Column(String(120), nullable=False, default="System")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    application = relationship("Application", back_populates="screening_records")


class ManualReviewRecord(Base):
    """Audit log of manual parsing corrections and rescreening decisions."""

    __tablename__ = "manual_reviews"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(
        Integer, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    screening_record_id = Column(
        Integer, ForeignKey("screening_records.id", ondelete="SET NULL"), nullable=True
    )
    reviewer_name = Column(String(120), nullable=False)
    reviewer_email = Column(String(255), nullable=False)
    reviewer_notes = Column(Text, nullable=False, default="")

    original_values = Column(JSON, nullable=False)
    corrected_values = Column(JSON, nullable=False)
    new_decision = Column(String(32), nullable=False)
    new_score = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    application = relationship("Application", back_populates="manual_reviews")
