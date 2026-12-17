import io
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

# Isolate automated tests completely from the live demonstration database and uploads.
_TEST_TMP_DIR = tempfile.TemporaryDirectory(prefix="hiresense_pytest_")
os.environ["HIRESENSE_DATABASE_URL"] = f"sqlite:///{Path(_TEST_TMP_DIR.name) / 'test_hiresense.db'}"
os.environ["HIRESENSE_UPLOAD_DIR"] = str(Path(_TEST_TMP_DIR.name) / "uploads")

import pytest
from docx import Document
from fastapi.testclient import TestClient

from app.core.config import DEMO_EMAIL, DEMO_PASSWORD
from app.core.security import hash_password
from app.db.database import Base, SessionLocal, engine
from app.main import app
from app.models.fairness import AuditDimensionConfig, AuditScheduleConfig
from app.models.job import Job, JobCriteriaVersion
from app.models.user import User


def make_pdf_bytes(text: str) -> bytes:
    """Create a minimal valid PDF 1.4 containing extractable text lines."""
    lines = [line for line in text.splitlines() if line.strip()] or [" "]
    ops = ["BT", "/F1 11 Tf", "50 750 Td"]
    for idx, line in enumerate(lines):
        escaped = (
            line.replace("\\", "\\\\")
            .replace("(", "\\(")
            .replace(")", "\\)")
        )
        # Keep ASCII safe characters for PDF Type1 Helvetica
        escaped = re.sub(r"[^\x20-\x7e]", " ", escaped)
        if idx > 0:
            ops.append("0 -14 Td")
        ops.append(f"({escaped}) Tj")
    ops.append("ET")
    stream_data = "\n".join(ops).encode("latin-1")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        (
            f"5 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
            + stream_data
            + b"\nendstream\nendobj\n"
        ),
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(pdf)


def make_image_only_pdf_bytes() -> bytes:
    """Create a valid PDF with an empty page (no extractable text stream)."""
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>\nendobj\n",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(b"xref\n0 4\n0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(pdf)


def make_docx_bytes(text: str, include_table: bool = False) -> bytes:
    """Create a synthetic DOCX resume in memory."""
    doc = Document()
    for line in text.splitlines():
        if line.strip():
            doc.add_paragraph(line)
    if include_table:
        table = doc.add_table(rows=1, cols=2)
        table.rows[0].cells[0].text = "Primary Stack"
        table.rows[0].cells[1].text = "Python, FastAPI"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def reset_isolated_database():
    """Rebuild clean schema in the temporary SQLite file for every test."""
    assert "test_hiresense.db" in str(engine.url), "Tests must never run against live hiresense.db"
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture()
def db_session():
    """Yield a clean SQLAlchemy session bound to the temporary test database."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def recruiter_user(db_session):
    """Create the demo recruiter account inside the isolated test DB."""
    user = User(
        email=DEMO_EMAIL,
        full_name="Ananya Verma",
        role="Senior Technical Recruiter",
        hashed_password=hash_password(DEMO_PASSWORD),
        is_active=True,
    )
    db_session.add(user)
    dim = AuditDimensionConfig(
        key="university_tier",
        label="University Tier (Synthetic Audit Metadata)",
        allowed_groups=["Tier 1", "Tier 2", "Tier 3"],
        is_active=True,
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(dim)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture()
def sample_jobs(db_session):
    """Create two active jobs (remote and on-site) plus one closed job in the test DB."""
    now = datetime.now(timezone.utc)
    bands = [
        {"label": "0–2 years", "min_years": 0.0, "max_years": 2.0, "score": 60},
        {"label": "2–5 years", "min_years": 2.0, "max_years": 5.0, "score": 82},
        {"label": "5+ years", "min_years": 5.0, "max_years": None, "score": 94},
    ]

    job_backend = Job(
        job_code="JOB-101",
        title="Backend Developer",
        department="Engineering",
        description="Build FastAPI and SQL services.",
        location="Hyderabad, IN",
        remote_eligible=True,
        status="active",
        current_version=1,
        application_count=0,
        created_at=now,
        updated_at=now,
    )
    job_frontend = Job(
        job_code="JOB-102",
        title="Frontend Developer",
        department="Engineering",
        description="Build React UI applications.",
        location="Bengaluru, IN",
        remote_eligible=False,
        status="active",
        current_version=1,
        application_count=0,
        created_at=now,
        updated_at=now,
    )
    job_closed = Job(
        job_code="JOB-103",
        title="Data Analyst",
        department="Analytics",
        description="Closed analyst opening.",
        location="Pune, IN",
        remote_eligible=False,
        status="closed",
        current_version=1,
        application_count=0,
        created_at=now,
        updated_at=now,
    )
    db_session.add_all([job_backend, job_frontend, job_closed])
    db_session.flush()

    crit_backend = JobCriteriaVersion(
        job_id=job_backend.id,
        version_number=1,
        mandatory_skills=["Python", "FastAPI", "SQL"],
        experience_bands=bands,
        screening_threshold=75,
        job_location=job_backend.location,
        remote_eligible=job_backend.remote_eligible,
        change_note="Initial test criteria",
        created_by="Ananya Verma",
        created_at=now,
    )
    crit_frontend = JobCriteriaVersion(
        job_id=job_frontend.id,
        version_number=1,
        mandatory_skills=["React", "JavaScript"],
        experience_bands=bands,
        screening_threshold=75,
        job_location=job_frontend.location,
        remote_eligible=job_frontend.remote_eligible,
        change_note="Initial test criteria",
        created_by="Ananya Verma",
        created_at=now,
    )
    crit_closed = JobCriteriaVersion(
        job_id=job_closed.id,
        version_number=1,
        mandatory_skills=["SQL", "Statistics"],
        experience_bands=bands,
        screening_threshold=70,
        job_location=job_closed.location,
        remote_eligible=job_closed.remote_eligible,
        change_note="Initial test criteria",
        created_by="Ananya Verma",
        created_at=now,
    )
    db_session.add_all([crit_backend, crit_frontend, crit_closed])
    db_session.commit()
    return {
        "backend": (job_backend, crit_backend),
        "frontend": (job_frontend, crit_frontend),
        "closed": (job_closed, crit_closed),
    }


@pytest.fixture()
def api_client(recruiter_user, sample_jobs):
    """FastAPI TestClient operating on the isolated temporary database."""
    with TestClient(app) as client:
        yield client


@pytest.fixture()
def auth_headers(api_client):
    """Authenticate demo recruiter and return Bearer authorization headers."""
    resp = api_client.post(
        "/api/auth/login",
        json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD, "remember_me": False},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
