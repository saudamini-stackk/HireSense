from app.services.resume_parser import MAX_FILE_SIZE_BYTES, parse_resume_bytes
from tests.conftest import make_docx_bytes, make_image_only_pdf_bytes, make_pdf_bytes


SAMPLE_TEXT = """Priya Nair
Email: priya.nair@example.com
Phone: +91 9876543210
Location: Bengaluru, IN
Total Experience: 3.5 years
Technical Skills: Python, FastAPI, SQL, Docker, Git
Applied Position: Backend Developer
"""


def test_parse_valid_txt_resume():
    """Verify deterministic extraction on clean TXT resume."""
    res = parse_resume_bytes(SAMPLE_TEXT.encode("utf-8"), "txt")
    assert res.parsing_status == "parsed"
    assert res.parsing_confidence >= 0.90
    assert res.full_name == "Priya Nair"
    assert res.email == "priya.nair@example.com"
    assert "Python" in res.skills and "FastAPI" in res.skills
    assert res.experience_years == 3.5
    assert res.location == "Bengaluru, IN"


def test_parse_valid_pdf_resume():
    """Verify deterministic extraction from synthetic PDF resume."""
    pdf_bytes = make_pdf_bytes(SAMPLE_TEXT)
    res = parse_resume_bytes(pdf_bytes, "pdf")
    assert res.parsing_status == "parsed"
    assert res.parsing_confidence >= 0.85
    assert res.email == "priya.nair@example.com"
    assert "FastAPI" in res.skills
    assert res.experience_years == 3.5


def test_parse_valid_docx_resume():
    """Verify deterministic extraction from synthetic DOCX resume including tables."""
    docx_bytes = make_docx_bytes(SAMPLE_TEXT, include_table=True)
    res = parse_resume_bytes(docx_bytes, "docx")
    assert res.parsing_status == "parsed"
    assert res.parsing_confidence >= 0.85
    assert res.full_name == "Priya Nair"
    assert "Python" in res.skills


def test_parse_empty_and_corrupted_resumes_never_silent_fail():
    """Empty, corrupted TXT/PDF/DOCX, and image-only PDFs record failure with 0 confidence."""
    empty_res = parse_resume_bytes(b"", "txt")
    assert empty_res.parsing_status == "failed"
    assert empty_res.parsing_confidence == 0.0
    assert empty_res.parsing_reasons

    corrupt_txt = parse_resume_bytes(b"\x00\xff\xfe\x01\x02binary", "txt")
    assert corrupt_txt.parsing_status == "failed"
    assert corrupt_txt.parsing_confidence == 0.0

    corrupt_pdf = parse_resume_bytes(b"%PDF-broken-payload", "pdf")
    assert corrupt_pdf.parsing_status == "failed"
    assert corrupt_pdf.parsing_confidence == 0.0

    corrupt_docx = parse_resume_bytes(b"not-a-zip-docx", "docx")
    assert corrupt_docx.parsing_status == "failed"
    assert corrupt_docx.parsing_confidence == 0.0

    scanned_pdf = parse_resume_bytes(make_image_only_pdf_bytes(), "pdf")
    assert scanned_pdf.parsing_status == "failed"
    assert "scanned" in " ".join(scanned_pdf.parsing_reasons).lower()


def test_parse_low_confidence_and_missing_important_fields():
    """Sparse resume missing experience/location yields low_confidence (<0.60) and reasons."""
    sparse = "Curriculum Vitae\nEmail: minimal@example.com\nSkill: Python"
    res = parse_resume_bytes(sparse.encode("utf-8"), "txt")
    assert res.parsing_status == "low_confidence"
    assert res.parsing_confidence < 0.60
    assert res.experience_years is None
    assert len(res.parsing_reasons) >= 3


def test_unsupported_extension_and_oversized_upload_blocked_by_api(api_client, auth_headers, sample_jobs):
    """API rejects unsupported extensions, empty files, and files exceeding MAX_FILE_SIZE_BYTES."""
    job_id = sample_jobs["backend"][0].id

    resp_bad_ext = api_client.post(
        "/api/applications/upload",
        headers=auth_headers,
        data={"job_id": str(job_id)},
        files=[("files", ("resume.exe", b"binary", "application/octet-stream"))],
    )
    assert resp_bad_ext.status_code == 200
    assert resp_bad_ext.json()["results"][0]["status"] == "error"
    assert "unsupported" in resp_bad_ext.json()["results"][0]["message"].lower()

    resp_empty = api_client.post(
        "/api/applications/upload",
        headers=auth_headers,
        data={"job_id": str(job_id)},
        files=[("files", ("empty_cv.txt", b"", "text/plain"))],
    )
    assert resp_empty.status_code == 200
    assert resp_empty.json()["results"][0]["status"] == "error"

    oversized = b"A" * (MAX_FILE_SIZE_BYTES + 10)
    resp_big = api_client.post(
        "/api/applications/upload",
        headers=auth_headers,
        data={"job_id": str(job_id)},
        files=[("files", ("huge_resume.txt", oversized, "text/plain"))],
    )
    assert resp_big.status_code == 200
    assert resp_big.json()["results"][0]["status"] == "error"
    assert "limit" in resp_big.json()["results"][0]["message"].lower()


def test_unreadable_pdf_upload_routed_to_manual_review_not_rejected(api_client, auth_headers, sample_jobs):
    """Scanned/unreadable PDF uploaded through endpoint routes to Manual review instead of silent rejection."""
    job_id = sample_jobs["backend"][0].id
    resp = api_client.post(
        "/api/applications/upload",
        headers=auth_headers,
        data={"job_id": str(job_id)},
        files=[("files", ("scanned_cv.pdf", make_image_only_pdf_bytes(), "application/pdf"))],
    )
    assert resp.status_code == 200
    result = resp.json()["results"][0]
    assert result["decision"] == "Manual review"
    assert result["parsing_status"] == "failed"
