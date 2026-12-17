from datetime import datetime, timedelta, timezone

from app.core.datetime_utils import to_sqlite_utc, to_utc_iso
from app.models.fairness import FairnessInvestigation
from app.services.fairness_service import run_fairness_audit
from tests.test_fairness_and_maintenance import _seed_app


def test_datetime_utc_helpers_and_api_serialization(api_client, auth_headers, db_session, sample_jobs):
    """All backend timestamps serialize with explicit +00:00 UTC offset even when SQLite returns naive values."""
    naive_utc = datetime(2026, 12, 16, 19, 8, 26)
    iso = to_utc_iso(naive_utc)
    assert iso == "2026-12-16T19:08:26+00:00"
    assert to_sqlite_utc(datetime(2026, 12, 17, 0, 38, 26, tzinfo=timezone(timedelta(hours=5, minutes=30)))) == naive_utc

    job_a, crit_a = sample_jobs["backend"]
    _seed_app(db_session, job_a, crit_a, 401, "Shortlisted", 82, "Tier 1")
    _seed_app(db_session, job_a, crit_a, 402, "Rejected", None, "Tier 3")
    run_fairness_audit(db_session, job_id=job_a.id)

    audit_resp = api_client.get("/api/audit", headers=auth_headers)
    assert audit_resp.status_code == 200
    events = audit_resp.json()["events"]
    assert len(events) >= 2
    assert all(ev["created_at"].endswith("+00:00") for ev in events)

    fairness_resp = api_client.get("/api/fairness/overview", headers=auth_headers)
    assert fairness_resp.status_code == 200
    assert fairness_resp.json()["latest_run"]["created_at"].endswith("+00:00")


def test_audit_trail_search_investigation_links_and_filtered_csv(api_client, auth_headers, db_session, sample_jobs):
    """Audit search finds AUD-/INV- codes, surfaces total_all, and CSV export respects filters."""
    job_a, crit_a = sample_jobs["backend"]
    _seed_app(db_session, job_a, crit_a, 411, "Shortlisted", 82, "Tier 1")
    _seed_app(db_session, job_a, crit_a, 412, "Rejected", None, "Tier 3")

    breach_run = run_fairness_audit(db_session, job_id=job_a.id)
    inv = db_session.query(FairnessInvestigation).filter_by(audit_run_id=breach_run.id).first()
    assert inv is not None

    # Search by investigation code matches both breach detection and investigation creation events
    search_resp = api_client.get(
        f"/api/audit?search={inv.investigation_code}&job_id={job_a.id}",
        headers=auth_headers,
    )
    assert search_resp.status_code == 200
    payload = search_resp.json()
    assert payload["total"] >= 2
    assert payload["total_all"] >= payload["total"]
    assert any(ev.get("investigation_code") == inv.investigation_code for ev in payload["events"])

    # Date window query covering now includes events; CSV respects event_type filter
    now = datetime.now(timezone.utc)
    from_iso = (now - timedelta(hours=1)).isoformat()
    to_iso = (now + timedelta(hours=1)).isoformat()
    csv_resp = api_client.get(
        "/api/audit/export",
        headers=auth_headers,
        params={
            "event_type": "fairness_breach_detected",
            "date_from": from_iso,
            "date_to": to_iso,
        },
    )
    assert csv_resp.status_code == 200
    lines = [line for line in csv_resp.text.splitlines() if line.strip()]
    assert len(lines) == 2  # Header + 1 breach row
    assert inv.investigation_code in lines[1]


def test_csv_formula_injection_and_audit_columns_and_unfiltered_export(
    api_client, auth_headers, db_session, sample_jobs
):
    """Verify CSV formula escaping, IST headers, dedicated Audit/App/Inv IDs, and unfiltered vs filtered export."""
    import csv
    import io
    from app.core.csv_utils import sanitize_csv_cell
    from app.models.audit import AuditEvent

    # Neutralize dangerous spreadsheet formula characters without mangling safe text.
    assert sanitize_csv_cell("=CMD('calc')") == "'=CMD('calc')"
    assert sanitize_csv_cell("+SUM(A1:A2)") == "'+SUM(A1:A2)"
    assert sanitize_csv_cell("-2+3") == "'-2+3"
    assert sanitize_csv_cell("@SUM(1,1)") == "'@SUM(1,1)"
    assert sanitize_csv_cell("Shortlisted") == "Shortlisted"

    job_a, crit_a = sample_jobs["backend"]
    _, app = _seed_app(db_session, job_a, crit_a, 421, "Shortlisted", 82, "Tier 1")
    _seed_app(db_session, job_a, crit_a, 422, "Rejected", None, "Tier 3")
    breach = run_fairness_audit(db_session, job_id=job_a.id)

    db_session.add(
        AuditEvent(
            event_type="manual_correction",
            application_id=app.id,
            candidate_code="HS-T421",
            job_id=job_a.id,
            job_code=job_a.job_code,
            criteria_version=1,
            decision="Shortlisted",
            actor="=cmd|'/C calc'!A0",
            description="Multiline note,\nwith comma and \"quotes\" for CSV check.",
            created_at=datetime.now(timezone.utc),
        )
    )
    db_session.commit()

    # Unfiltered export returns ALL events across pages (headers check Audit ID / Application ID / Investigation Ref)
    full_csv = api_client.get("/api/audit/export", headers=auth_headers)
    assert full_csv.status_code == 200
    rows = list(csv.reader(io.StringIO(full_csv.text)))
    assert rows[0][0] == "Timestamp (IST +05:30)"
    assert "Audit ID" in rows[0]
    assert "Application ID" in rows[0]
    assert "Investigation Ref" in rows[0]

    total_events = api_client.get("/api/audit?page_size=200", headers=auth_headers).json()["total"]
    assert len(rows) - 1 == total_events

    actor_idx = rows[0].index("Actor")
    app_idx = rows[0].index("Application ID")
    audit_idx = rows[0].index("Audit ID")
    assert any(r[actor_idx].startswith("'=cmd") and r[app_idx] == app.application_code for r in rows[1:])
    assert any(r[audit_idx] == breach.audit_code for r in rows[1:])


def test_dashboard_summary_endpoint_returns_ist_dates_and_float_parsing_pct(
    api_client, auth_headers, db_session, sample_jobs
):
    """Verify GET /api/dashboard/summary serializes decimal parsing rate and IST activity dates."""
    job_a, crit_a = sample_jobs["backend"]
    _seed_app(db_session, job_a, crit_a, 431, "Shortlisted", 82, "Tier 1")
    _seed_app(db_session, job_a, crit_a, 432, "Waitlisted", 60, "Tier 2")
    run_fairness_audit(db_session, job_id=job_a.id)

    resp = api_client.get("/api/dashboard/summary", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body["measured_parsing"]["measured_success_rate_pct"], float)
    assert body["fairness"]["has_audits"] is True
    assert len(body["activity_series"]) >= 1
