"""Recurring fairness audit maintenance scheduler.

Runs an in-process background polling loop while the FastAPI server is online,
executes due job-cohort fairness audits without blocking recruitment requests,
prevents duplicate runs within 60 seconds, and recovers missed cycles after restart.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.models.candidate import Application
from app.models.fairness import AuditScheduleConfig
from app.models.job import Job
from app.services.audit_service import record_audit_event
from app.services.fairness_service import run_fairness_audit

FREQUENCY_DELTAS = {
    "daily": timedelta(days=1),
    "weekly": timedelta(days=7),
    "monthly": timedelta(days=30),
}

_scheduler_lock = asyncio.Lock()


def compute_next_run(from_dt: datetime, frequency: str) -> datetime:
    return from_dt + FREQUENCY_DELTAS.get(frequency, timedelta(days=7))


def ensure_schedule_config(db: Session) -> AuditScheduleConfig:
    cfg = db.query(AuditScheduleConfig).first()
    if cfg is None:
        now = datetime.now(timezone.utc)
        cfg = AuditScheduleConfig(
            enabled=True,
            frequency="weekly",
            dimension="university_tier",
            last_run_at=None,
            next_run_at=now + timedelta(days=7),
            last_run_status="Scheduled (pending first run)",
            updated_by="System",
        )
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def execute_scheduled_audit_cycle(db: Session, triggered_by: str = "Scheduled Maintenance") -> dict:
    """
    Execute scheduled fairness audits across active jobs with completed applications.
    Prevents duplicate runs within 60 seconds and logs failures transparently.
    """
    cfg = ensure_schedule_config(db)
    now = datetime.now(timezone.utc)

    # Guard against accidental duplicate execution within the same minute
    if cfg.last_run_at is not None:
        last_aware = (
            cfg.last_run_at.replace(tzinfo=timezone.utc)
            if cfg.last_run_at.tzinfo is None
            else cfg.last_run_at
        )
        if (now - last_aware).total_seconds() < 60:
            return {"status": "skipped_duplicate", "runs_created": 0}

    runs_created = 0
    try:
        active_jobs = db.query(Job).filter(Job.status == "active").all()
        for job in active_jobs:
            completed_count = (
                db.query(Application.id)
                .filter(
                    Application.job_id == job.id,
                    Application.current_status.in_(["Shortlisted", "Waitlisted", "Rejected"]),
                )
                .count()
            )
            if completed_count == 0:
                continue
            run_fairness_audit(
                db,
                job_id=job.id,
                dimension=cfg.dimension,
                trigger_type="scheduled",
                triggered_by=triggered_by,
                notes=f"Automated {cfg.frequency} fairness audit.",
            )
            runs_created += 1

        cfg.last_run_at = now
        cfg.next_run_at = compute_next_run(now, cfg.frequency)
        cfg.last_run_status = f"Completed ({runs_created} job audit(s))"
        cfg.last_error = None
        db.commit()
        return {"status": "completed", "runs_created": runs_created}
    except Exception as exc:
        db.rollback()
        cfg = ensure_schedule_config(db)
        cfg.last_run_at = now
        cfg.next_run_at = compute_next_run(now, cfg.frequency)
        cfg.last_run_status = "Failed"
        cfg.last_error = str(exc)
        record_audit_event(
            db,
            event_type="scheduler_failed",
            actor=triggered_by,
            description=f"Scheduled fairness audit failed: {exc}",
        )
        db.commit()
        return {"status": "failed", "error": str(exc), "runs_created": runs_created}


async def scheduler_loop() -> None:
    """Lightweight in-process asyncio loop polling every 30s for due fairness audits."""
    while True:
        try:
            await asyncio.sleep(30)
            async with _scheduler_lock:
                db = SessionLocal()
                try:
                    cfg = ensure_schedule_config(db)
                    # Recover any scheduled cycle whose due timestamp passed while the server was offline.
                    if cfg.enabled and cfg.next_run_at is not None:
                        next_aware = (
                            cfg.next_run_at.replace(tzinfo=timezone.utc)
                            if cfg.next_run_at.tzinfo is None
                            else cfg.next_run_at
                        )
                        if datetime.now(timezone.utc) >= next_aware:
                            execute_scheduled_audit_cycle(db)
                finally:
                    db.close()
        except asyncio.CancelledError:
            break
        except Exception:
            # Keep background task alive; errors inside execute_scheduled_audit_cycle are logged
            pass
