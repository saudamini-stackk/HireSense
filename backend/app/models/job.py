from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import relationship

from app.db.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Job(Base):
    """Recruitment job opening with versioned screening criteria."""

    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    job_code = Column(String(24), unique=True, index=True, nullable=False)
    title = Column(String(160), nullable=False)
    department = Column(String(100), nullable=False, index=True)
    description = Column(Text, nullable=False)
    location = Column(String(120), nullable=False, index=True)
    remote_eligible = Column(Boolean, nullable=False, default=False)
    status = Column(String(20), nullable=False, default="active", index=True)
    current_version = Column(Integer, nullable=False, default=1)
    application_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)

    criteria_versions = relationship(
        "JobCriteriaVersion",
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="JobCriteriaVersion.version_number.desc()",
    )


class JobCriteriaVersion(Base):
    """Immutable snapshot of screening criteria for audit traceability."""

    __tablename__ = "job_criteria_versions"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number = Column(Integer, nullable=False)
    mandatory_skills = Column(JSON, nullable=False)
    experience_bands = Column(JSON, nullable=False)
    screening_threshold = Column(Integer, nullable=False)
    # Job location and remote eligibility affect screening outcomes, so snapshots store them.
    # Nullable for pre-existing historical rows whose prior location could not be verified.
    job_location = Column(String(120), nullable=True)
    remote_eligible = Column(Boolean, nullable=True)
    change_note = Column(String(255), nullable=True)
    created_by = Column(String(120), nullable=False, default="Recruiter")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    job = relationship("Job", back_populates="criteria_versions")
