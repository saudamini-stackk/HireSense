from app.core.config import DEMO_EMAIL, DEMO_PASSWORD
from app.models.audit import AuditEvent
from app.models.candidate import Application, ManualReviewRecord
from app.models.job import JobCriteriaVersion
from tests.conftest import make_image_only_pdf_bytes


def test_auth_login_invalid_credentials_and_protected_routes(api_client):
    """Valid login returns JWT; wrong password returns 401; protected endpoints reject unauthenticated callers."""
    unauth = api_client.get("/api/jobs")
    assert unauth.status_code == 401

    bad = api_client.post(
        "/api/auth/login",
        json={"email": DEMO_EMAIL, "password": "wrong-password", "remember_me": False},
    )
    assert bad.status_code == 401

    ok = api_client.post(
        "/api/auth/login",
        json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD, "remember_me": True},
    )
    assert ok.status_code == 200
    assert ok.json()["access_token"]


def test_persistence_manual_review_rescreen_and_criteria_versioning(api_client, auth_headers, sample_jobs, db_session):
    """Verify persistent applications, manual review rescreening history, audit events, and criteria versioning."""
    backend_id = sample_jobs["backend"][0].id

    # 1. Update screening criteria -> creates v2 without erasing v1
    crit_resp = api_client.post(
        f"/api/jobs/{backend_id}/criteria",
        headers=auth_headers,
        json={
            "mandatory_skills": ["Python", "FastAPI", "SQL"],
            "experience_bands": [
                {"label": "0–2 years", "min_years": 0, "max_years": 2, "score": 62},
                {"label": "2–5 years", "min_years": 2, "max_years": 5, "score": 84},
                {"label": "5+ years", "min_years": 5, "max_years": None, "score": 95},
            ],
            "screening_threshold": 75,
            "change_note": "Adjusted junior band score",
        },
    )
    assert crit_resp.status_code == 201
    assert db_session.query(JobCriteriaVersion).filter_by(job_id=backend_id).count() == 2

    # 2. Upload unreadable resume -> Manual review -> Verify & rescreen preserves original + creates review log
    up_resp = api_client.post(
        "/api/applications/upload",
        headers=auth_headers,
        data={"job_id": str(backend_id)},
        files=[("files", ("unreadable.pdf", make_image_only_pdf_bytes(), "application/pdf"))],
    )
    assert up_resp.status_code == 200
    app_id = up_resp.json()["results"][0]["application_id"]

    rescreen = api_client.post(
        f"/api/manual-review/{app_id}/rescreen",
        headers=auth_headers,
        json={
            "full_name": "Verified Candidate",
            "email": "verified@example.com",
            "phone": "+91 9000011111",
            "location": "Hyderabad, IN",
            "skills": ["Python", "FastAPI", "SQL"],
            "experience_years": 4.0,
            "reviewer_notes": "Verified fields from original scan.",
        },
    )
    assert rescreen.status_code == 200
    assert rescreen.json()["new_decision"] == "Shortlisted"
    assert rescreen.json()["criteria_version"] == 2

    persisted_app = db_session.query(Application).filter_by(id=app_id).first()
    assert persisted_app.current_status == "Shortlisted"
    assert db_session.query(ManualReviewRecord).filter_by(application_id=app_id).count() == 1
    assert db_session.query(AuditEvent).filter_by(application_id=app_id).count() >= 2


def test_criteria_versioning_for_location_and_remote_changes(api_client, auth_headers, sample_jobs, db_session):
    """Location and remote eligibility edits create criteria snapshots, while description edits do not."""
    from app.services.screening_engine import evaluate_application

    frontend_job, v1 = sample_jobs["frontend"]
    base_payload = {
        "title": frontend_job.title,
        "department": frontend_job.department,
        "description": "Updated engineering job description without screening rule changes.",
        "location": frontend_job.location,
        "remote_eligible": frontend_job.remote_eligible,
        "mandatory_skills": v1.mandatory_skills,
        "experience_bands": v1.experience_bands,
        "screening_threshold": v1.screening_threshold,
    }

    # Unrelated description edit must NOT create a new criteria version
    desc_resp = api_client.put(f"/api/jobs/{frontend_job.id}", headers=auth_headers, json=base_payload)
    assert desc_resp.status_code == 200
    assert desc_resp.json()["current_version"] == 1
    assert db_session.query(JobCriteriaVersion).filter_by(job_id=frontend_job.id).count() == 1

    # Changing location + remote_eligible MUST create immutable v2 snapshot
    loc_payload = {
        **base_payload,
        "location": "Pune, IN",
        "remote_eligible": True,
        "change_note": "Relocated role to Pune with remote work allowed",
    }
    loc_resp = api_client.put(f"/api/jobs/{frontend_job.id}", headers=auth_headers, json=loc_payload)
    assert loc_resp.status_code == 200
    body = loc_resp.json()
    assert body["current_version"] == 2
    assert body["active_criteria"]["job_location"] == "Pune, IN"
    assert body["active_criteria"]["remote_eligible"] is True

    # Historical v1 snapshot retains Bengaluru + on-site only when screening against v1
    versions = (
        db_session.query(JobCriteriaVersion)
        .filter_by(job_id=frontend_job.id)
        .order_by(JobCriteriaVersion.version_number.asc())
        .all()
    )
    assert len(versions) == 2
    assert versions[0].job_location == "Bengaluru, IN"
    assert versions[0].remote_eligible is False

    # Screening a Mumbai candidate uses v1 (on-site Bengaluru -> Waitlisted) vs v2 (remote -> Shortlisted)
    db_session.refresh(frontend_job)
    out_v1 = evaluate_application(
        parsing_status="parsed",
        parsing_confidence=0.9,
        parsing_reasons=[],
        skills=["React", "JavaScript"],
        experience_years=3.0,
        location="Mumbai, IN",
        job=frontend_job,
        criteria=versions[0],
    )
    out_v2 = evaluate_application(
        parsing_status="parsed",
        parsing_confidence=0.9,
        parsing_reasons=[],
        skills=["React", "JavaScript"],
        experience_years=3.0,
        location="Mumbai, IN",
        job=frontend_job,
        criteria=versions[1],
    )
    assert out_v1.decision == "Waitlisted"
    assert out_v1.remote_eligible_used is False
    assert out_v2.decision == "Shortlisted"
    assert out_v2.remote_eligible_used is True


def test_manual_verification_does_not_inflate_automated_parsing_reliability(
    api_client, auth_headers, sample_jobs, db_session
):
    """Manual review recovery leaves original automated parser counts and pass rate unchanged."""
    from app.services.quality_service import compute_parsing_reliability

    backend_id = sample_jobs["backend"][0].id
    up_resp = api_client.post(
        "/api/applications/upload",
        headers=auth_headers,
        data={"job_id": str(backend_id)},
        files=[("files", ("scanned.pdf", make_image_only_pdf_bytes(), "application/pdf"))],
    )
    assert up_resp.status_code == 200
    app_id = up_resp.json()["results"][0]["application_id"]

    before_stats = compute_parsing_reliability(db_session)
    assert before_stats["total_resumes_processed"] == 1
    assert before_stats["confidence_pass_count"] == 0
    assert before_stats["confidence_pass_rate_pct"] == 0.0
    assert before_stats["recorded_parsing_failures"] == 1
    assert before_stats["manual_review_count"] == 1
    assert before_stats["manually_verified_count"] == 0

    rescreen = api_client.post(
        f"/api/manual-review/{app_id}/rescreen",
        headers=auth_headers,
        json={
            "full_name": "Recovered Candidate",
            "email": "recovered@example.com",
            "phone": "+91 9000022222",
            "location": "Hyderabad, IN",
            "skills": ["Python", "FastAPI", "SQL"],
            "experience_years": 3.5,
            "reviewer_notes": "Entered fields manually from scan.",
        },
    )
    assert rescreen.status_code == 200
    assert rescreen.json()["new_decision"] == "Shortlisted"

    db_session.expire_all()
    persisted = db_session.query(Application).filter_by(id=app_id).first()
    assert persisted.original_parsing_confidence == 0.0
    assert persisted.original_parsing_status == "failed"
    assert persisted.manual_verified is True

    after_stats = compute_parsing_reliability(db_session)
    assert after_stats["total_resumes_processed"] == 1
    assert after_stats["confidence_pass_count"] == 0
    assert after_stats["confidence_pass_rate_pct"] == 0.0
    assert after_stats["recorded_parsing_failures"] == 1
    assert after_stats["manual_review_count"] == 0
    assert after_stats["manually_verified_count"] == 1
