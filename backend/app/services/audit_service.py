from sqlalchemy.orm import Session

from app.models.audit import AuditEvent


def record_audit_event(
    db: Session,
    *,
    event_type: str,
    description: str,
    actor: str = "System",
    application_id: int | None = None,
    candidate_code: str | None = None,
    job_id: int | None = None,
    job_code: str | None = None,
    criteria_version: int | None = None,
    decision: str | None = None,
    metadata_json: dict | None = None,
) -> AuditEvent:
    """Persist an immutable traceability event to the audit_events table."""
    event = AuditEvent(
        event_type=event_type,
        application_id=application_id,
        candidate_code=candidate_code,
        job_id=job_id,
        job_code=job_code,
        criteria_version=criteria_version,
        decision=decision,
        actor=actor,
        description=description,
        metadata_json=metadata_json,
    )
    db.add(event)
    return event
