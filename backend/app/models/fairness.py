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

from app.db.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AuditDimensionConfig(Base):
    """Configurable synthetic audit dimension and declared group labels."""

    __tablename__ = "audit_dimensions"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(64), unique=True, index=True, nullable=False)
    label = Column(String(120), nullable=False)
    allowed_groups = Column(JSON, nullable=False, default=list)
    description = Column(Text, nullable=False, default="")
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class FairnessAuditRun(Base):
    """Immutable snapshot of a computed fairness audit across a comparable job cohort."""

    __tablename__ = "fairness_audit_runs"

    id = Column(Integer, primary_key=True, index=True)
    audit_code = Column(String(24), unique=True, index=True, nullable=False)
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    job_code = Column(String(24), nullable=False)
    job_title = Column(String(160), nullable=False)
    criteria_version = Column(Integer, nullable=True)
    dimension = Column(String(64), nullable=False, index=True)
    dimension_label = Column(String(120), nullable=False)
    date_from = Column(DateTime(timezone=True), nullable=True)
    date_to = Column(DateTime(timezone=True), nullable=True)

    trigger_type = Column(String(24), nullable=False, default="manual")
    triggered_by = Column(String(120), nullable=False, default="Recruiter")

    overall_outcome = Column(String(40), nullable=False)
    groups_evaluated = Column(Integer, nullable=False, default=0)
    applications_included = Column(Integer, nullable=False, default=0)
    applications_excluded = Column(Integer, nullable=False, default=0)
    exclusion_breakdown = Column(JSON, nullable=False, default=dict)
    lowest_parity_ratio = Column(Float, nullable=True)
    breaches_detected = Column(Integer, nullable=False, default=0)
    mixed_criteria_versions = Column(Boolean, nullable=False, default=False)
    small_sample_warning = Column(Boolean, nullable=False, default=False)

    group_results = Column(JSON, nullable=False, default=list)
    denominator_policy = Column(Text, nullable=False)
    notes = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)


class FairnessInvestigation(Base):
    """Persistent breach investigation and corrective-action record."""

    __tablename__ = "fairness_investigations"

    id = Column(Integer, primary_key=True, index=True)
    investigation_code = Column(String(24), unique=True, index=True, nullable=False)
    audit_run_id = Column(
        Integer, ForeignKey("fairness_audit_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    job_code = Column(String(24), nullable=False)
    job_title = Column(String(160), nullable=False)
    dimension = Column(String(64), nullable=False)
    affected_group = Column(String(120), nullable=False)
    detected_parity_ratio = Column(Float, nullable=False)

    status = Column(String(32), nullable=False, default="Open", index=True)
    assigned_reviewer = Column(String(120), nullable=False, default="Recruiter")
    suspected_cause = Column(String(64), nullable=True)
    investigation_notes = Column(Text, nullable=False, default="")
    corrective_action = Column(Text, nullable=False, default="")
    follow_up_audit_id = Column(
        Integer, ForeignKey("fairness_audit_runs.id", ondelete="SET NULL"), nullable=True
    )
    resolution_history = Column(JSON, nullable=False, default=list)

    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)
    resolved_at = Column(DateTime(timezone=True), nullable=True)


class AuditScheduleConfig(Base):
    """Persistent configuration and execution timestamps for scheduled fairness audits."""

    __tablename__ = "audit_schedule_configs"

    id = Column(Integer, primary_key=True, index=True)
    enabled = Column(Boolean, nullable=False, default=True)
    frequency = Column(String(24), nullable=False, default="weekly")
    dimension = Column(String(64), nullable=False, default="university_tier")
    last_run_at = Column(DateTime(timezone=True), nullable=True)
    next_run_at = Column(DateTime(timezone=True), nullable=True)
    last_run_status = Column(String(64), nullable=False, default="Not yet executed")
    last_error = Column(Text, nullable=True)
    updated_by = Column(String(120), nullable=False, default="System")
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)
