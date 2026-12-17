from app.models.candidate import Application, Candidate
from app.services.resume_parser import _extract_email


def _resume_txt(name: str, email: str, skills: str, exp: str, location: str, applied: str | None = None) -> bytes:
    lines = [
        name,
        f"Email: {email}",
        "Phone: +91 9811122233",
        f"Location: {location}",
        f"Total Experience: {exp}",
        f"Technical Skills: {skills}",
    ]
    if applied:
        lines.append(f"Applied Position: {applied}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def test_job_specific_and_bulk_resume_upload(api_client, auth_headers, sample_jobs):
    """Job-specific bulk upload parses, screens, and persists multiple resumes under one job."""
    backend_id = sample_jobs["backend"][0].id
    r1 = _resume_txt("Karan Mehta", "karan@example.com", "Python, FastAPI, SQL", "4 years", "Hyderabad, IN")
    r2 = _resume_txt("Neha Rao", "neha@example.com", "HTML, CSS", "3 years", "Hyderabad, IN")

    resp = api_client.post(
        "/api/applications/upload",
        headers=auth_headers,
        data={"job_id": str(backend_id)},
        files=[
            ("files", ("karan_cv.txt", r1, "text/plain")),
            ("files", ("neha_cv.txt", r2, "text/plain")),
        ],
    )
    assert resp.status_code == 200
    results = resp.json()["results"]
    assert len(results) == 2
    assert results[0]["decision"] == "Shortlisted"
    assert results[1]["decision"] == "Rejected"


def test_smart_intake_explicit_alias_and_inferred_roles(api_client, auth_headers, sample_jobs):
    """Smart bulk upload auto-resolves explicit/alias role matches and stages ambiguous/no-role items."""
    backend_id = sample_jobs["backend"][0].id
    frontend_id = sample_jobs["frontend"][0].id

    explicit_backend = _resume_txt(
        "Rohan Das", "rohan@example.com", "Python, FastAPI, SQL", "4 years", "Hyderabad, IN",
        applied="Backend Developer",
    )
    alias_frontend = _resume_txt(
        "Meera Iyer", "meera@example.com", "React, JavaScript, CSS", "3 years", "Bengaluru, IN",
        applied="React Developer",
    )
    inferred_only = _resume_txt(
        "Suresh Kulkarni", "suresh@example.com", "Python, FastAPI, SQL, Docker", "5 years", "Hyderabad, IN",
        applied=None,
    )
    unclassified = _resume_txt(
        "Tanya Kapoor", "tanya@example.com", "Communication, Documentation", "2 years", "Delhi, IN",
        applied=None,
    )

    resp = api_client.post(
        "/api/intake/smart-upload",
        headers=auth_headers,
        files=[
            ("files", ("rohan.txt", explicit_backend, "text/plain")),
            ("files", ("meera.txt", alias_frontend, "text/plain")),
            ("files", ("suresh.txt", inferred_only, "text/plain")),
            ("files", ("tanya.txt", unclassified, "text/plain")),
        ],
    )
    assert resp.status_code == 200
    data = resp.json()
    by_file = {item["filename"]: item for item in data["results"]}

    assert by_file["rohan.txt"]["assignment_status"] == "Explicit Match"
    assert by_file["rohan.txt"]["status"] == "screened"
    assert by_file["rohan.txt"]["job_code"] == sample_jobs["backend"][0].job_code

    assert by_file["meera.txt"]["assignment_status"] == "Explicit Match"
    assert by_file["meera.txt"]["status"] == "screened"
    assert by_file["meera.txt"]["job_code"] == sample_jobs["frontend"][0].job_code

    # Inferred skills must never auto-confirm or reject without recruiter confirmation
    assert by_file["suresh.txt"]["status"] == "pending_assignment"
    assert by_file["suresh.txt"]["suggested_job_id"] == backend_id
    assert by_file["tanya.txt"]["status"] == "pending_assignment"

    # Manual assignment update + confirmation screens staged item
    suresh_id = by_file["suresh.txt"]["intake_id"]
    patch_resp = api_client.patch(
        f"/api/intake/{suresh_id}/assignment",
        headers=auth_headers,
        json={"job_id": backend_id},
    )
    assert patch_resp.status_code == 200
    confirm_resp = api_client.post(
        f"/api/intake/{suresh_id}/confirm",
        headers=auth_headers,
        json={"job_id": backend_id},
    )
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["decision"] == "Shortlisted"


def test_duplicate_prevention_cross_mode_and_multi_job_candidate(api_client, auth_headers, sample_jobs, db_session):
    """Block duplicate for same job across intake modes; allow same candidate to apply to a second job."""
    backend_id = sample_jobs["backend"][0].id
    frontend_id = sample_jobs["frontend"][0].id

    resume = _resume_txt(
        "Arjun Verma",
        "arjun@example.com",
        "Python, FastAPI, SQL, React, JavaScript",
        "4 years",
        "Bengaluru, IN",
        applied="Backend Developer",
    )

    # First submission via smart intake resolves to Backend Developer
    first = api_client.post(
        "/api/intake/smart-upload",
        headers=auth_headers,
        files=[("files", ("arjun.txt", resume, "text/plain"))],
    )
    assert first.status_code == 200
    assert first.json()["results"][0]["status"] == "screened"

    # Cross-mode duplicate attempt via job-specific upload to the SAME Backend job must be blocked
    dup = api_client.post(
        "/api/applications/upload",
        headers=auth_headers,
        data={"job_id": str(backend_id)},
        files=[("files", ("arjun_copy.txt", resume, "text/plain"))],
    )
    assert dup.status_code == 200
    assert dup.json()["results"][0]["status"] == "duplicate"

    # Same candidate applying to a DIFFERENT job (Frontend Developer) succeeds with 1 candidate entity
    second_job = api_client.post(
        "/api/applications/upload",
        headers=auth_headers,
        data={"job_id": str(frontend_id)},
        files=[("files", ("arjun.txt", resume, "text/plain"))],
    )
    assert second_job.status_code == 200
    assert second_job.json()["results"][0]["status"] == "processed"

    assert db_session.query(Candidate).count() == 1
    assert db_session.query(Application).count() == 2


def test_closed_job_upload_rejected_and_email_regex_validation(api_client, auth_headers, sample_jobs):
    """Closed jobs reject uploads with 400 and malformed emails are not misclassified as valid."""
    closed_id = sample_jobs["closed"][0].id
    resume = _resume_txt("Divya Menon", "divya@example.com", "SQL, Statistics", "3 years", "Pune, IN")

    resp = api_client.post(
        "/api/applications/upload",
        headers=auth_headers,
        data={"job_id": str(closed_id)},
        files=[("files", ("divya.txt", resume, "text/plain"))],
    )
    assert resp.status_code == 400
    assert "closed" in resp.json()["detail"].lower()
    assert _extract_email("Email: invalid-email-address") is None
