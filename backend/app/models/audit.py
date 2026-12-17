from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, String, Text

from app.db.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AuditEvent(Base):
    """Persistent traceability event log for uploads, parsing, screening, and reviews."""

    __tablename__ = "audit_events"

    id = Column(Integer, primary_key=True, index=True)
    event_type = Column(String(48), nullable=False, index=True)
    application_id = Column(
        Integer, ForeignKey("applications.id", ondelete="SET NULL"), nullable=True, index=True
    )
    candidate_code = Column(String(24), nullable=True, index=True)
    job_id = Column(
        Integer, ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    job_code = Column(String(24), nullable=True)
    criteria_version = Column(Integer, nullable=True)
    decision = Column(String(32), nullable=True)
    actor = Column(String(120), nullable=False, default="System")
    description = Column(Text, nullable=False)
    metadata_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
