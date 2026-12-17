"""Audit Trail API routes for HireSense.

Exposes searchable, paginated compliance logs and filtered CSV exports covering
resume intake, deterministic screening, criteria revisions, fairness audits, and investigations.
"""

import csv
import io
import re
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.csv_utils import format_csv_timestamp, sanitize_csv_cell
from app.core.datetime_utils import to_sqlite_utc, to_utc_iso
from app.core.security import get_current_user
from app.db.database import get_db
from app.models.audit import AuditEvent
from app.models.candidate import Application
from app.models.fairness import FairnessInvestigation
from app.models.user import User

router = APIRouter(prefix="/api/audit", tags=["audit"])

AUDIT_CODE_PATTERN = re.compile(r"\bAUD-\d{4}\b")
INV_CODE_PATTERN = re.compile(r"\bINV-\d{4}\b")


def _investigation_ref_map(db: Session) -> dict[tuple[int | None, str], str]:
    """Build a lookup map from (job_id, affected_group) to investigation codes without editing logs."""
    refs: dict[tuple[int | None, str], str] = {}
    for inv in db.query(FairnessInvestigation).all():
        if inv.job_id and inv.affected_group:
            refs[(inv.job_id, inv.affected_group.lower())] = inv.investigation_code
    return refs


def _application_code_map(db: Session, events: list[AuditEvent]) -> dict[int, str]:
    """Load public APP-XXXX codes for any audit events linked to an application ID."""
    app_ids = {ev.application_id for ev in events if ev.application_id is not None}
    if not app_ids:
        return {}
    rows = db.query(Application.id, Application.application_code).filter(Application.id.in_(app_ids)).all()
    return {row[0]: row[1] for row in rows}


def _extract_linked_investigation(ev: AuditEvent, inv_map: dict[tuple[int | None, str], str]) -> str | None:
    """Resolve an investigation reference from an event description or matching breach scope."""
    if ev.description:
        direct_match = INV_CODE_PATTERN.search(ev.description)
        if direct_match:
            return direct_match.group(0)
        if ev.event_type == "fairness_breach_detected" and ev.job_id:
            desc_lower = ev.description.lower()
            for (j_id, grp_lower), inv_code in inv_map.items():
                if j_id == ev.job_id and f"'{grp_lower}'" in desc_lower:
                    return inv_code
    return None


def _extract_audit_code(description: str | None) -> str | None:
    """Extract referenced AUD-XXXX identifier from an event narrative when present."""
    if not description:
        return None
    match = AUDIT_CODE_PATTERN.search(description)
    return match.group(0) if match else None


def _query_audit_events(
    db: Session,
    *,
    search: str | None,
    event_type: str | None,
    job_id: int | None,
    date_from: datetime | None,
    date_to: datetime | None,
) -> tuple[list[AuditEvent], dict[int, str | None], dict[int, str]]:
    """Filter chronological audit events using combined event type, job, local-date UTC bounds, and text search."""
    query = db.query(AuditEvent)
    if event_type and event_type != "all":
        query = query.filter(AuditEvent.event_type == event_type)
    if job_id is not None:
        query = query.filter(AuditEvent.job_id == job_id)
    if date_from is not None:
        query = query.filter(AuditEvent.created_at >= to_sqlite_utc(date_from))
    if date_to is not None:
        query = query.filter(AuditEvent.created_at <= to_sqlite_utc(date_to))

    events = query.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).all()
    inv_map = _investigation_ref_map(db)
    app_code_map = _application_code_map(db, events)
    linked_inv = {ev.id: _extract_linked_investigation(ev, inv_map) for ev in events}

    q = (search or "").strip().lower()
    if not q:
        return events, linked_inv, app_code_map

    # Match query terms against identifiers (AUD-, INV-, APP-, HS-), actor names, and descriptions.
    filtered = []
    for ev in events:
        inv_ref = linked_inv.get(ev.id) or ""
        app_code = app_code_map.get(ev.application_id, "") if ev.application_id else ""
        haystack = " ".join(
            [
                ev.event_type or "",
                ev.candidate_code or "",
                app_code,
                ev.job_code or "",
                f"app-{ev.application_id}" if ev.application_id else "",
                f"v{ev.criteria_version}" if ev.criteria_version else "",
                ev.decision or "",
                ev.actor or "",
                inv_ref,
                ev.description or "",
            ]
        ).lower()
        if q in haystack:
            filtered.append(ev)
    return filtered, linked_inv, app_code_map


@router.get("")
def list_audit_events(
    search: str | None = Query(default=None),
    event_type: str | None = Query(default=None),
    job_id: int | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Retrieve persistent, paginated audit events (20 per page by default) with linked references."""
    filtered, linked_inv, app_code_map = _query_audit_events(
        db,
        search=search,
        event_type=event_type,
        job_id=job_id,
        date_from=date_from,
        date_to=date_to,
    )
    total_all = db.query(AuditEvent.id).count()
    total = len(filtered)
    total_pages = max(1, (total + page_size - 1) // page_size)
    safe_page = min(page, total_pages)
    start = (safe_page - 1) * page_size
    paginated = filtered[start : start + page_size]

    return {
        "events": [
            {
                "id": ev.id,
                "event_type": ev.event_type,
                "application_id": ev.application_id,
                "application_code": app_code_map.get(ev.application_id) if ev.application_id else None,
                "candidate_code": ev.candidate_code,
                "job_id": ev.job_id,
                "job_code": ev.job_code,
                "criteria_version": ev.criteria_version,
                "decision": ev.decision,
                "actor": ev.actor,
                "audit_code": _extract_audit_code(ev.description),
                "investigation_code": linked_inv.get(ev.id),
                "description": ev.description,
                "created_at": to_utc_iso(ev.created_at),
            }
            for ev in paginated
        ],
        "total": total,
        "total_all": total_all,
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.get("/export")
def export_audit_csv(
    search: str | None = Query(default=None),
    event_type: str | None = Query(default=None),
    job_id: int | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Export all matching audit trail events across all pages with formula-safe escaping and IST timestamps."""
    filtered, linked_inv, app_code_map = _query_audit_events(
        db,
        search=search,
        event_type=event_type,
        job_id=job_id,
        date_from=date_from,
        date_to=date_to,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Timestamp (IST +05:30)",
            "Event Type",
            "Candidate ID",
            "Application ID",
            "Job Code",
            "Criteria Version",
            "Decision",
            "Audit ID",
            "Investigation Ref",
            "Actor",
            "Description",
        ]
    )
    for ev in filtered:
        app_code = app_code_map.get(ev.application_id, "") if ev.application_id else ""
        audit_code = _extract_audit_code(ev.description) or ""
        inv_code = linked_inv.get(ev.id) or ""
        writer.writerow(
            [
                sanitize_csv_cell(format_csv_timestamp(ev.created_at)),
                sanitize_csv_cell(ev.event_type),
                sanitize_csv_cell(ev.candidate_code or ""),
                sanitize_csv_cell(app_code),
                sanitize_csv_cell(ev.job_code or ""),
                sanitize_csv_cell(f"v{ev.criteria_version}" if ev.criteria_version else ""),
                sanitize_csv_cell(ev.decision or ""),
                sanitize_csv_cell(audit_code),
                sanitize_csv_cell(inv_code),
                sanitize_csv_cell(ev.actor),
                sanitize_csv_cell(ev.description),
            ]
        )
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="hiresense_audit_trail.csv"'},
    )
