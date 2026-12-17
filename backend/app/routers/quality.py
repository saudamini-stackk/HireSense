from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.services.audit_service import record_audit_event
from app.services.quality_service import load_saved_report, run_automated_test_suite

router = APIRouter(prefix="/api/quality", tags=["system-quality"])


@router.get("/report")
def get_quality_report(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Return latest automated test/coverage report, CFG data, and DB parsing reliability metrics."""
    return load_saved_report(db)


@router.post("/run-tests")
async def trigger_automated_tests(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Run the fixed, isolated backend pytest + coverage.py suite without blocking recruitment traffic.
    Requires authenticated recruiter credentials.
    """
    report = await run_in_threadpool(
        run_automated_test_suite,
        db,
        triggered_by=current_user.full_name,
    )
    summary = report.get("summary", {})
    record_audit_event(
        db,
        event_type="quality_tests_executed",
        decision=report.get("status", "completed").capitalize(),
        actor=current_user.full_name,
        description=(
            f"Executed automated white-box test suite: {summary.get('passed', 0)}/"
            f"{summary.get('total_tests', 0)} passed, "
            f"{summary.get('statement_coverage_pct', 0)}% statement and "
            f"{summary.get('branch_coverage_pct', 0)}% branch coverage."
        ),
    )
    db.commit()
    return report
