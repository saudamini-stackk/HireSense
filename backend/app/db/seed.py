import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.config import DEMO_EMAIL, DEMO_PASSWORD, UPLOAD_DIR
from app.core.security import hash_password
from app.db.database import Base, SessionLocal, engine
from app.db.migrate import ensure_schema_upgrades
from app.models.candidate import Application, Candidate, ScreeningRecord
from app.models.fairness import (  # noqa: F401
    AuditDimensionConfig,
    AuditScheduleConfig,
    FairnessAuditRun,
    FairnessInvestigation,
)
from app.models.intake import IntakeStagedResume  # noqa: F401
from app.models.job import Job, JobCriteriaVersion
from app.models.user import User
from app.services.audit_service import record_audit_event
from app.services.resume_parser import parse_resume_bytes
from app.services.scheduler_service import ensure_schedule_config
from app.services.screening_engine import evaluate_application


def seed_database() -> None:
    """Create database tables, apply safe schema upgrades, and insert seed records if empty."""
    Base.metadata.create_all(bind=engine)
    ensure_schema_upgrades(engine)
    db: Session = SessionLocal()
    try:
        _seed_demo_user(db)
        _seed_demo_jobs(db)
        _seed_phase3_applications(db)
        _seed_phase4_fairness_data(db)
        ensure_schedule_config(db)
    finally:
        db.close()


def _seed_demo_user(db: Session) -> None:
    existing = db.query(User).filter(User.email == DEMO_EMAIL).first()
    if existing is None:
        db.add(
            User(
                email=DEMO_EMAIL,
                full_name="Recruiter",
                role="Lead Recruiter",
                initials="HR",
                hashed_password=hash_password(DEMO_PASSWORD),
                is_active=True,
            )
        )
        db.commit()


def _seed_demo_jobs(db: Session) -> None:
    if db.query(Job.id).first() is not None:
        return

    now = datetime.now(timezone.utc)
    seed_jobs = [
        {
            "job_code": "JOB-001",
            "title": "Frontend Developer",
            "department": "Engineering",
            "description": (
                "Build accessible, high-clarity recruitment workflows in React and modern CSS. "
                "Collaborate closely with backend engineers on explainable candidate views."
            ),
            "location": "Bengaluru, IN",
            "remote_eligible": True,
            "status": "active",
            "application_count": 0,
            "created_at": now - timedelta(days=14),
            "updated_at": now - timedelta(days=2),
            "versions": [
                {
                    "version_number": 1,
                    "mandatory_skills": ["React", "JavaScript", "CSS"],
                    "experience_bands": [
                        {"label": "0–2 years", "min_years": 0, "max_years": 2, "score": 60},
                        {"label": "2–5 years", "min_years": 2, "max_years": 5, "score": 85},
                        {"label": "5+ years", "min_years": 5, "max_years": None, "score": 95},
                    ],
                    "screening_threshold": 70,
                    "change_note": "Initial screening criteria",
                    "created_at": now - timedelta(days=14),
                },
                {
                    "version_number": 2,
                    "mandatory_skills": ["React", "JavaScript", "CSS", "Accessibility"],
                    "experience_bands": [
                        {"label": "0–2 years", "min_years": 0, "max_years": 2, "score": 65},
                        {"label": "2–5 years", "min_years": 2, "max_years": 5, "score": 88},
                        {"label": "5+ years", "min_years": 5, "max_years": None, "score": 96},
                    ],
                    "screening_threshold": 75,
                    "change_note": "Added Accessibility requirement and raised shortlist threshold to 75",
                    "created_at": now - timedelta(days=2),
                },
            ],
        },
        {
            "job_code": "JOB-002",
            "title": "Backend Developer",
            "department": "Engineering",
            "description": (
                "Design and maintain REST APIs with Python, FastAPI, and relational databases. "
                "Ensure clean validation, audit logging, and deterministic data persistence."
            ),
            "location": "Hyderabad, IN",
            "remote_eligible": True,
            "status": "active",
            "application_count": 0,
            "created_at": now - timedelta(days=11),
            "updated_at": now - timedelta(days=4),
            "versions": [
                {
                    "version_number": 1,
                    "mandatory_skills": ["Python", "FastAPI", "SQL"],
                    "experience_bands": [
                        {"label": "0–2 years", "min_years": 0, "max_years": 2, "score": 58},
                        {"label": "2–4 years", "min_years": 2, "max_years": 4, "score": 82},
                        {"label": "4+ years", "min_years": 4, "max_years": None, "score": 94},
                    ],
                    "screening_threshold": 70,
                    "change_note": "Initial screening criteria",
                    "created_at": now - timedelta(days=11),
                }
            ],
        },
        {
            "job_code": "JOB-003",
            "title": "Data Analyst",
            "department": "Analytics",
            "description": (
                "Analyze hiring funnel metrics, selection-rate parity, and data quality across "
                "recruitment cohorts. Produce transparent reports for governance reviews."
            ),
            "location": "Pune, IN",
            "remote_eligible": False,
            "status": "active",
            "application_count": 0,
            "created_at": now - timedelta(days=9),
            "updated_at": now - timedelta(days=5),
            "versions": [
                {
                    "version_number": 1,
                    "mandatory_skills": ["SQL", "Python", "Statistics"],
                    "experience_bands": [
                        {"label": "0–1 years", "min_years": 0, "max_years": 1, "score": 55},
                        {"label": "1–3 years", "min_years": 1, "max_years": 3, "score": 78},
                        {"label": "3+ years", "min_years": 3, "max_years": None, "score": 90},
                    ],
                    "screening_threshold": 68,
                    "change_note": "Initial screening criteria",
                    "created_at": now - timedelta(days=9),
                }
            ],
        },
        {
            "job_code": "JOB-004",
            "title": "Software Engineer",
            "department": "Engineering",
            "description": (
                "Contribute across full-stack modules, automated testing, and code quality tooling "
                "within an agile product engineering team."
            ),
            "location": "Chennai, IN",
            "remote_eligible": True,
            "status": "active",
            "application_count": 0,
            "created_at": now - timedelta(days=7),
            "updated_at": now - timedelta(days=3),
            "versions": [
                {
                    "version_number": 1,
                    "mandatory_skills": ["Data Structures", "Python", "Git"],
                    "experience_bands": [
                        {"label": "0–2 years", "min_years": 0, "max_years": 2, "score": 65},
                        {"label": "2–5 years", "min_years": 2, "max_years": 5, "score": 85},
                        {"label": "5+ years", "min_years": 5, "max_years": None, "score": 95},
                    ],
                    "screening_threshold": 72,
                    "change_note": "Initial screening criteria",
                    "created_at": now - timedelta(days=7),
                }
            ],
        },
        {
            "job_code": "JOB-005",
            "title": "QA Automation Engineer",
            "department": "Quality",
            "description": (
                "Build deterministic API and UI verification suites, branch-coverage checks, and "
                "regression pipelines for hiring workflows."
            ),
            "location": "Mumbai, IN",
            "remote_eligible": False,
            "status": "closed",
            "application_count": 0,
            "created_at": now - timedelta(days=20),
            "updated_at": now - timedelta(days=6),
            "versions": [
                {
                    "version_number": 1,
                    "mandatory_skills": ["Pytest", "Playwright", "API Testing"],
                    "experience_bands": [
                        {"label": "0–1 years", "min_years": 0, "max_years": 1, "score": 55},
                        {"label": "1–3 years", "min_years": 1, "max_years": 3, "score": 72},
                        {"label": "3+ years", "min_years": 3, "max_years": None, "score": 90},
                    ],
                    "screening_threshold": 70,
                    "change_note": "Initial screening criteria",
                    "created_at": now - timedelta(days=20),
                }
            ],
        },
    ]

    for item in seed_jobs:
        versions = item.pop("versions")
        job = Job(
            **item,
            current_version=versions[-1]["version_number"],
        )
        db.add(job)
        db.flush()

        for v in versions:
            db.add(
                JobCriteriaVersion(
                    job_id=job.id,
                    version_number=v["version_number"],
                    mandatory_skills=v["mandatory_skills"],
                    experience_bands=v["experience_bands"],
                    screening_threshold=v["screening_threshold"],
                    job_location=job.location,
                    remote_eligible=job.remote_eligible,
                    change_note=v["change_note"],
                    created_by="Recruiter",
                    created_at=v["created_at"],
                )
            )

    db.commit()


def _create_seed_application(
    db: Session,
    *,
    job: Job,
    latest_criteria: JobCriteriaVersion,
    candidate_code: str,
    application_code: str,
    filename: str,
    resume_text: str,
    applied_at: datetime,
    audit_attributes: dict,
) -> None:
    raw_bytes = resume_text.encode("utf-8")
    file_hash = hashlib.sha256(raw_bytes).hexdigest()
    stored_name = f"seed_{uuid.uuid4().hex[:10]}_{filename}"
    (UPLOAD_DIR / stored_name).write_bytes(raw_bytes)

    parsed = parse_resume_bytes(
        raw_bytes,
        "txt",
        extra_known_skills=latest_criteria.mandatory_skills,
    )
    outcome = evaluate_application(
        parsing_status=parsed.parsing_status,
        parsing_confidence=parsed.parsing_confidence,
        parsing_reasons=parsed.parsing_reasons,
        skills=parsed.skills,
        experience_years=parsed.experience_years,
        location=parsed.location,
        job=job,
        criteria=latest_criteria,
    )

    candidate = db.query(Candidate).filter(Candidate.candidate_code == candidate_code).first()
    if candidate is None:
        candidate = Candidate(
            candidate_code=candidate_code,
            full_name=parsed.full_name or "Unknown Candidate",
            email=parsed.email,
            phone=parsed.phone,
            location=parsed.location,
            skills=parsed.skills,
            experience_years=parsed.experience_years,
            audit_attributes=audit_attributes,
            created_at=applied_at,
            updated_at=applied_at,
        )
        db.add(candidate)
        db.flush()

    application = Application(
        application_code=application_code,
        candidate_id=candidate.id,
        job_id=job.id,
        original_filename=filename,
        stored_filename=stored_name,
        file_type="txt",
        file_size_bytes=len(raw_bytes),
        file_hash=file_hash,
        extracted_text=parsed.extracted_text,
        parsed_name=parsed.full_name,
        parsed_email=parsed.email,
        parsed_phone=parsed.phone,
        parsed_skills=parsed.skills,
        parsed_experience_years=parsed.experience_years,
        parsed_location=parsed.location,
        intake_source="seed",
        parsing_confidence=parsed.parsing_confidence,
        parsing_status=parsed.parsing_status,
        original_parsing_confidence=parsed.parsing_confidence,
        original_parsing_status=parsed.parsing_status,
        manual_verified=False,
        parsing_reasons=parsed.parsing_reasons,
        current_status=outcome.decision,
        current_status_type=outcome.decision_type,
        current_score=outcome.score,
        current_criteria_version=latest_criteria.version_number,
        is_seed=True,
        applied_at=applied_at,
        updated_at=applied_at,
    )
    db.add(application)
    db.flush()

    db.add(
        ScreeningRecord(
            application_id=application.id,
            job_id=job.id,
            criteria_version_id=latest_criteria.id,
            criteria_version_number=latest_criteria.version_number,
            score=outcome.score,
            threshold_used=outcome.threshold_used,
            decision=outcome.decision,
            decision_type=outcome.decision_type,
            matched_skills=outcome.matched_skills,
            missing_skills=outcome.missing_skills,
            experience_years_used=outcome.experience_years_used,
            experience_band_label=outcome.experience_band_label,
            location_matched=outcome.location_matched,
            remote_eligible_used=outcome.remote_eligible_used,
            explanation=outcome.explanation,
            trigger_source="seed",
            triggered_by="System",
            created_at=applied_at,
        )
    )

    record_audit_event(
        db,
        event_type="resume_uploaded",
        application_id=application.id,
        candidate_code=candidate.candidate_code,
        job_id=job.id,
        job_code=job.job_code,
        criteria_version=latest_criteria.version_number,
        actor="Seed Loader",
        description=f"Seeded synthetic resume {filename} for {job.title} ({job.job_code}).",
    )
    if parsed.parsing_confidence < 0.6:
        record_audit_event(
            db,
            event_type="parsing_low_confidence",
            application_id=application.id,
            candidate_code=candidate.candidate_code,
            job_id=job.id,
            job_code=job.job_code,
            criteria_version=latest_criteria.version_number,
            decision=outcome.decision,
            actor="Resume Parser",
            description=(
                f"Low parsing confidence ({parsed.parsing_confidence:.2f}) on "
                f"{filename}; routed to manual review."
            ),
        )
    else:
        record_audit_event(
            db,
            event_type="screening_completed",
            application_id=application.id,
            candidate_code=candidate.candidate_code,
            job_id=job.id,
            job_code=job.job_code,
            criteria_version=latest_criteria.version_number,
            decision=outcome.decision,
            actor="Screening Engine",
            description=outcome.explanation,
        )


def _seed_phase3_applications(db: Session) -> None:
    if db.query(Application.id).first() is not None:
        return

    jobs_by_code = {j.job_code: j for j in db.query(Job).all()}
    now = datetime.now(timezone.utc)

    synthetic_resumes = [
        {
            "candidate_code": "HS-0412",
            "application_code": "APP-0001",
            "job_code": "JOB-001",
            "filename": "aarav_mehta_resume.txt",
            "applied_at": now - timedelta(days=1),
            "audit_attributes": {"university_tier": "Tier 1"},
            "text": (
                "Name: Aarav Mehta\n"
                "Email: aarav.mehta@example.com\n"
                "Phone: +91 98450 11223\n"
                "Location: Bengaluru, IN\n"
                "Experience: 5.5 years of frontend engineering experience\n"
                "Skills: React, JavaScript, TypeScript, CSS, Accessibility, Git\n"
                "Summary: Built accessible enterprise recruitment dashboards and design systems.\n"
            ),
        },
        {
            "candidate_code": "HS-0087",
            "application_code": "APP-0002",
            "job_code": "JOB-001",
            "filename": "ishita_kapoor_resume.txt",
            "applied_at": now - timedelta(days=1, hours=3),
            "audit_attributes": {"university_tier": "Tier 2"},
            "text": (
                "Name: Ishita Kapoor\n"
                "Email: ishita.kapoor@example.com\n"
                "Phone: +91 98201 44556\n"
                "Location: Bengaluru, IN\n"
                "Experience: 3.5 years of frontend development experience\n"
                "Skills: React, JavaScript, CSS, Accessibility, HTML\n"
                "Summary: Developed responsive React interfaces with strong WCAG compliance.\n"
            ),
        },
        {
            "candidate_code": "HS-0105",
            "application_code": "APP-0003",
            "job_code": "JOB-002",
            "filename": "rohan_shah_incomplete.txt",
            "applied_at": now - timedelta(days=2),
            "audit_attributes": {"university_tier": "Tier 2"},
            "text": (
                "Name: Rohan Shah\n"
                "Email: rohan.shah@example.com\n"
                "Location: Hyderabad, IN\n"
                "Notes: Portfolio link unavailable in exported document.\n"
            ),
        },
        {
            "candidate_code": "HS-0126",
            "application_code": "APP-0004",
            "job_code": "JOB-003",
            "filename": "meera_joshi_resume.txt",
            "applied_at": now - timedelta(days=2, hours=5),
            "audit_attributes": {"university_tier": "Tier 2"},
            "text": (
                "Name: Meera Joshi\n"
                "Email: meera.joshi@example.com\n"
                "Phone: +91 97654 33221\n"
                "Location: Pune, IN\n"
                "Experience: 0.8 years of analytics experience\n"
                "Skills: SQL, Python, Statistics, Excel\n"
                "Summary: Analyzed cohort conversion rates and prepared weekly summary sheets.\n"
            ),
        },
        {
            "candidate_code": "HS-0208",
            "application_code": "APP-0005",
            "job_code": "JOB-003",
            "filename": "dev_sharma_resume.txt",
            "applied_at": now - timedelta(days=3),
            "audit_attributes": {"university_tier": "Tier 3"},
            "text": (
                "Name: Dev Sharma\n"
                "Email: dev.sharma@example.com\n"
                "Phone: +91 98111 77889\n"
                "Location: Pune, IN\n"
                "Experience: 2.5 years of data operations experience\n"
                "Skills: SQL, Python, Power BI\n"
                "Summary: Built SQL reporting pipelines and operational dashboards.\n"
            ),
        },
    ]

    for item in synthetic_resumes:
        job = jobs_by_code.get(item["job_code"])
        if not job:
            continue
        latest_criteria = (
            db.query(JobCriteriaVersion)
            .filter(JobCriteriaVersion.job_id == job.id)
            .order_by(JobCriteriaVersion.version_number.desc())
            .first()
        )
        if not latest_criteria:
            continue
        _create_seed_application(
            db,
            job=job,
            latest_criteria=latest_criteria,
            candidate_code=item["candidate_code"],
            application_code=item["application_code"],
            filename=item["filename"],
            resume_text=item["text"],
            applied_at=item["applied_at"],
            audit_attributes=item["audit_attributes"],
        )

    db.flush()
    for job in db.query(Job).all():
        job.application_count = db.query(Application.id).filter(Application.job_id == job.id).count()
    db.commit()


def _seed_phase4_fairness_data(db: Session) -> None:
    """
    Idempotently seed audit dimensions and synthetic fairness cohort resumes processed
    through the actual screening engine to demonstrate:
      - Passing parity (JOB-001 + Undeclared group separation + Small sample warning)
      - Exact 80.0% parity (JOB-004: Tier 1 5/5=100%, Tier 2 4/5=80%)
      - Failing parity breach (JOB-002: Tier 1 3/3=100%, Tier 3 1/3=33.3% + Manual Review excluded)
      - Zero shortlisted undefined parity (JOB-003)
    """
    if db.query(AuditDimensionConfig.id).first() is None:
        db.add_all(
            [
                AuditDimensionConfig(
                    key="university_tier",
                    label="University Tier (Synthetic)",
                    allowed_groups=["Tier 1", "Tier 2", "Tier 3"],
                    description=(
                        "Explicitly declared synthetic university-tier metadata for evaluating "
                        "potential institutional bias without using university reputation in scoring."
                    ),
                    is_active=True,
                ),
                AuditDimensionConfig(
                    key="gender_cohort",
                    label="Gender Cohort (Synthetic)",
                    allowed_groups=["Cohort A", "Cohort B"],
                    description="Optional configurable synthetic cohort attribute for parity auditing.",
                    is_active=True,
                ),
            ]
        )
        db.commit()

    # Ensure original 5 seeded candidates carry explicit university_tier metadata if unset
    initial_tiers = {
        "HS-0412": {"university_tier": "Tier 1", "gender_cohort": "Cohort A"},
        "HS-0087": {"university_tier": "Tier 2", "gender_cohort": "Cohort B"},
        "HS-0105": {"university_tier": "Tier 2", "gender_cohort": "Cohort A"},
        "HS-0126": {"university_tier": "Tier 2", "gender_cohort": "Cohort B"},
        "HS-0208": {"university_tier": "Tier 3", "gender_cohort": "Cohort A"},
    }
    for code, attrs in initial_tiers.items():
        cand = db.query(Candidate).filter(Candidate.candidate_code == code).first()
        if cand is not None and not cand.audit_attributes:
            cand.audit_attributes = attrs
    db.commit()

    # Check if Phase 4 synthetic fairness cohort was already seeded
    if db.query(Candidate.id).filter(Candidate.candidate_code == "HS-0601").first() is not None:
        return

    jobs_by_code = {j.job_code: j for j in db.query(Job).all()}
    now = datetime.now(timezone.utc)

    # Find safe starting index for application_code so existing user uploads are untouched
    existing_app_count = db.query(Application.id).count()
    app_seq = existing_app_count + 1

    fairness_cohort = [
        # JOB-001 (Frontend Developer): Tier 3 shortlisted + Undeclared group shortlisted
        ("HS-0601", "JOB-001", "ananya_sen.txt", {"university_tier": "Tier 3"}, "Ananya Sen", "ananya.sen@example.com", "Bengaluru, IN", "4 years", "React, JavaScript, CSS, Accessibility"),
        ("HS-0602", "JOB-001", "nikhil_bose.txt", {}, "Nikhil Bose", "nikhil.bose@example.com", "Bengaluru, IN", "3.5 years", "React, JavaScript, CSS, Accessibility"),
        # JOB-004 (Software Engineer): Exact 80.0% parity (Tier 1: 5/5=100%, Tier 2: 4/5=80%)
        ("HS-0603", "JOB-004", "t1_swe_1.txt", {"university_tier": "Tier 1"}, "Riya Nair", "riya.nair@example.com", "Chennai, IN", "3 years", "Data Structures, Python, Git"),
        ("HS-0604", "JOB-004", "t1_swe_2.txt", {"university_tier": "Tier 1"}, "Siddharth Kulkarni", "siddharth.k@example.com", "Chennai, IN", "4 years", "Data Structures, Python, Git"),
        ("HS-0605", "JOB-004", "t1_swe_3.txt", {"university_tier": "Tier 1"}, "Pooja Menon", "pooja.menon@example.com", "Chennai, IN", "5.5 years", "Data Structures, Python, Git"),
        ("HS-0606", "JOB-004", "t1_swe_4.txt", {"university_tier": "Tier 1"}, "Aditya Verma", "aditya.verma@example.com", "Chennai, IN", "2.5 years", "Data Structures, Python, Git"),
        ("HS-0607", "JOB-004", "t1_swe_5.txt", {"university_tier": "Tier 1"}, "Nandini Das", "nandini.das@example.com", "Chennai, IN", "3.5 years", "Data Structures, Python, Git"),
        ("HS-0608", "JOB-004", "t2_swe_1.txt", {"university_tier": "Tier 2"}, "Kunal Bansal", "kunal.bansal@example.com", "Chennai, IN", "3 years", "Data Structures, Python, Git"),
        ("HS-0609", "JOB-004", "t2_swe_2.txt", {"university_tier": "Tier 2"}, "Sneha Pillai", "sneha.pillai@example.com", "Chennai, IN", "4.5 years", "Data Structures, Python, Git"),
        ("HS-0610", "JOB-004", "t2_swe_3.txt", {"university_tier": "Tier 2"}, "Harshvardhan Joshi", "harsh.joshi@example.com", "Chennai, IN", "2.5 years", "Data Structures, Python, Git"),
        ("HS-0611", "JOB-004", "t2_swe_4.txt", {"university_tier": "Tier 2"}, "Divya Reddy", "divya.reddy@example.com", "Chennai, IN", "5 years", "Data Structures, Python, Git"),
        ("HS-0612", "JOB-004", "t2_swe_5.txt", {"university_tier": "Tier 2"}, "Pranav Saxena", "pranav.saxena@example.com", "Chennai, IN", "1 year", "Data Structures, Python, Git"),
        # JOB-002 (Backend Developer): Failing audit (Tier 1: 3/3=100%, Tier 3: 1/3=33.3% -> Breach!)
        ("HS-0613", "JOB-002", "t1_be_1.txt", {"university_tier": "Tier 1"}, "VarunDesai", "varun.desai@example.com", "Hyderabad, IN", "3 years", "Python, FastAPI, SQL"),
        ("HS-0614", "JOB-002", "t1_be_2.txt", {"university_tier": "Tier 1"}, "Shruti Iyer", "shruti.iyer@example.com", "Hyderabad, IN", "4.5 years", "Python, FastAPI, SQL"),
        ("HS-0615", "JOB-002", "t1_be_3.txt", {"university_tier": "Tier 1"}, "ManishTiwari", "manish.tiwari@example.com", "Hyderabad, IN", "2.5 years", "Python, FastAPI, SQL"),
        ("HS-0616", "JOB-002", "t3_be_1.txt", {"university_tier": "Tier 3"}, "Deepak Chauhan", "deepak.chauhan@example.com", "Hyderabad, IN", "3 years", "Python, FastAPI, SQL"),
        ("HS-0617", "JOB-002", "t3_be_2.txt", {"university_tier": "Tier 3"}, "Komal Mishra", "komal.mishra@example.com", "Hyderabad, IN", "1 year", "Python, FastAPI, SQL"),
        ("HS-0618", "JOB-002", "t3_be_3.txt", {"university_tier": "Tier 3"}, "Akash Yadav", "akash.yadav@example.com", "Hyderabad, IN", "3 years", "Python, SQL"),
    ]

    for idx, row in enumerate(fairness_cohort):
        cand_code, job_code, fname, attrs, full_name, email, loc, exp_str, skills_str = row
        # Clean accidental camel names if any
        if full_name == "VarunDesai":
            full_name = "Varun Desai"
        if full_name == "ManishTiwari":
            full_name = "Manish Tiwari"

        job = jobs_by_code.get(job_code)
        if not job:
            continue
        latest_criteria = (
            db.query(JobCriteriaVersion)
            .filter(JobCriteriaVersion.job_id == job.id)
            .order_by(JobCriteriaVersion.version_number.desc())
            .first()
        )
        if not latest_criteria:
            continue

        while db.query(Application.id).filter(Application.application_code == f"APP-{app_seq:04d}").first():
            app_seq += 1
        app_code = f"APP-{app_seq:04d}"
        app_seq += 1

        text = (
            f"Name: {full_name}\n"
            f"Email: {email}\n"
            f"Phone: +91 98000 {10000 + idx}\n"
            f"Location: {loc}\n"
            f"Experience: {exp_str} of software engineering experience\n"
            f"Skills: {skills_str}\n"
            f"Summary: Synthetic demonstration candidate for {job.title} evaluation.\n"
        )
        _create_seed_application(
            db,
            job=job,
            latest_criteria=latest_criteria,
            candidate_code=cand_code,
            application_code=app_code,
            filename=fname,
            resume_text=text,
            applied_at=now - timedelta(hours=idx + 1),
            audit_attributes=attrs,
        )

    db.flush()
    for job in db.query(Job).all():
        job.application_count = db.query(Application.id).filter(Application.job_id == job.id).count()
    db.commit()
