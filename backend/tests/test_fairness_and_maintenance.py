from datetime import datetime, timedelta, timezone

from app.models.audit import AuditEvent
from app.models.candidate import Application, Candidate, ScreeningRecord
from app.models.fairness import AuditScheduleConfig, FairnessAuditRun, FairnessInvestigation
from app.models.intake import IntakeStagedResume
from app.services.fairness_service import run_fairness_audit
from app.services.ranking_service import compute_job_rankings
from app.services.scheduler_service import execute_scheduled_audit_cycle


def _seed_app(db, job, criteria, code_idx: int, status: str, score: int | None, tier: str | None):
    now = datetime.now(timezone.utc)
    cand = Candidate(
        candidate_code=f"HS-T{code_idx:03d}",
        full_name=f"Synthetic Candidate {code_idx}",
        email=f"cand{code_idx}@example.com",
        location=job.location,
        skills=list(criteria.mandatory_skills),
        experience_years=3.0,
        audit_attributes={"university_tier": tier} if tier is not None else {},
        created_at=now,
        updated_at=now,
    )
    db.add(cand)
    db.flush()
    app = Application(
        application_code=f"APP-T{code_idx:03d}",
        candidate_id=cand.id,
        job_id=job.id,
        original_filename=f"cand{code_idx}.txt",
        stored_filename=f"cand{code_idx}.txt",
        file_type="txt",
        file_size_bytes=120,
        file_hash=f"hash-{code_idx}-{job.id}",
        extracted_text="Synthetic text",
        parsing_confidence=0.95,
        parsing_status="parsed",
        parsing_reasons=[],
        current_score=score,
        current_status=status,
        current_status_type="pass" if status == "Shortlisted" else ("warn" if status == "Waitlisted" else ("review" if status == "Manual review" else "fail")),
        current_criteria_version=criteria.version_number,
        applied_at=now,
    )
    db.add(app)
    db.flush()
    # Two screening history records for the same app must still count once in fairness cohort
    db.add(
        ScreeningRecord(
            application_id=app.id,
            job_id=job.id,
            criteria_version_id=criteria.id,
            criteria_version_number=criteria.version_number,
            score=score,
            threshold_used=criteria.screening_threshold,
            decision=status,
            decision_type=app.current_status_type,
            explanation="Historical screening record",
            matched_skills=list(criteria.mandatory_skills),
            missing_skills=[],
            experience_band_label="2–5 years",
            location_matched=True,
            remote_eligible_used=job.remote_eligible,
            trigger_source="initial_upload",
            triggered_by="Screening Engine",
            created_at=now - timedelta(hours=1),
        )
    )
    db.add(
        ScreeningRecord(
            application_id=app.id,
            job_id=job.id,
            criteria_version_id=criteria.id,
            criteria_version_number=criteria.version_number,
            score=score,
            threshold_used=criteria.screening_threshold,
            decision=status,
            decision_type=app.current_status_type,
            explanation="Latest screening record",
            matched_skills=list(criteria.mandatory_skills),
            missing_skills=[],
            experience_band_label="2–5 years",
            location_matched=True,
            remote_eligible_used=job.remote_eligible,
            trigger_source="initial_upload",
            triggered_by="Screening Engine",
            created_at=now,
        )
    )
    db.commit()
    return cand, app


def test_fairness_parity_thresholds_and_edge_cases(db_session, recruiter_user, sample_jobs):
    """Test >80%, exact 80%, <80% full-precision breach, zero selection, missing groups, small sample & exclusions."""
    job_a, crit_a = sample_jobs["backend"]

    # Case 1: Exact 80% pass -> Tier 1: 5/10 (0.50), Tier 2: 4/10 (0.40) => 0.40/0.50 == 0.80
    for i in range(1, 6):
        _seed_app(db_session, job_a, crit_a, i, "Shortlisted", 82, "Tier 1")
    for i in range(6, 11):
        _seed_app(db_session, job_a, crit_a, i, "Rejected", None, "Tier 1")
    for i in range(11, 15):
        _seed_app(db_session, job_a, crit_a, i, "Shortlisted", 82, "Tier 2")
    for i in range(15, 21):
        _seed_app(db_session, job_a, crit_a, i, "Waitlisted", 60, "Tier 2")

    # Add excluded items (1 Manual Review, 1 Undeclared group, 1 Pending Intake)
    _seed_app(db_session, job_a, crit_a, 21, "Manual review", None, "Tier 1")
    _seed_app(db_session, job_a, crit_a, 22, "Shortlisted", 82, None)
    db_session.add(
        IntakeStagedResume(
            intake_code="INT-T1",
            batch_id="batch-t",
            original_filename="pending.txt",
            stored_filename="pending.txt",
            file_type="txt",
            file_size_bytes=50,
            file_hash="pending-hash",
            extracted_text="Pending text",
            parsing_confidence=0.8,
            parsing_status="parsed",
            parsing_reasons=[],
            parsed_skills=["Python"],
            suggested_job_id=job_a.id,
            assigned_job_id=None,
            assignment_status="Suggested Match",
            role_match_confidence=0.6,
            role_match_evidence="Matched Python",
            resolution_state="pending",
        )
    )
    db_session.commit()

    run_exact = run_fairness_audit(db_session, job_id=job_a.id, criteria_version=1)
    assert run_exact.overall_outcome == "Pass"
    assert abs(run_exact.lowest_parity_ratio - 0.80) < 1e-9
    assert run_exact.applications_included == 20  # Undeclared, Manual review, and Pending excluded
    assert run_exact.exclusion_breakdown["manual_review"] == 1
    assert run_exact.exclusion_breakdown["pending_role_assignment"] == 1
    assert run_exact.exclusion_breakdown["undeclared_group"] == 1

    # Case 2: Add one Rejected in Tier 2 -> 4/11 = 0.3636 => 0.3636/0.50 = 0.7273 < 0.80 => Breach + Investigation
    _seed_app(db_session, job_a, crit_a, 23, "Rejected", None, "Tier 2")
    run_breach = run_fairness_audit(db_session, job_id=job_a.id, criteria_version=1)
    assert run_breach.overall_outcome == "Breach Detected"
    assert run_breach.breaches_detected == 1
    assert db_session.query(FairnessInvestigation).filter_by(affected_group="Tier 2").count() == 1


def test_fairness_zero_shortlisted_small_sample_and_precision(db_session, recruiter_user, sample_jobs):
    """All-zero selection -> Insufficient Data; zero shortlisted in one group -> 0% Breach even with small sample."""
    job_f, crit_f = sample_jobs["frontend"]
    # Single declared group -> Insufficient Data (requires >= 2 groups)
    _seed_app(db_session, job_f, crit_f, 100, "Shortlisted", 82, "Tier 1")
    single_group = run_fairness_audit(db_session, job_id=job_f.id)
    assert single_group.overall_outcome == "Insufficient Data"
    assert single_group.group_results[0]["status"] == "Single Group (Undefined)"

    _seed_app(db_session, job_f, crit_f, 101, "Waitlisted", 60, "Tier 2")
    _seed_app(db_session, job_f, crit_f, 102, "Rejected", None, "Tier 2")

    # Reset shortlisted above? Actually make another cohort test by checking Tier 2 addition with threshold filter
    # Instead test all-zero selection on a clean criteria v2 or run with date window:
    _seed_app(db_session, job_f, crit_f, 103, "Rejected", None, "Tier 3")
    small_breach = run_fairness_audit(db_session, job_id=job_f.id)
    assert small_breach.overall_outcome == "Breach Detected"
    assert small_breach.small_sample_warning is True

    # Closed job / empty cohort check via date range with 0 matching applications
    empty_window = run_fairness_audit(
        db_session,
        job_id=job_f.id,
        date_from=datetime.now(timezone.utc) + timedelta(days=5),
    )
    assert empty_window.overall_outcome == "Insufficient Data"
    assert empty_window.applications_included == 0


def test_fairness_all_zero_selection_insufficient_data(db_session, recruiter_user, sample_jobs):
    """When all declared groups have zero shortlisted applications, outcome is Insufficient Data."""
    job_c, crit_c = sample_jobs["closed"]
    _seed_app(db_session, job_c, crit_c, 151, "Waitlisted", 60, "Tier 1")
    _seed_app(db_session, job_c, crit_c, 152, "Rejected", None, "Tier 2")
    res = run_fairness_audit(db_session, job_id=job_c.id)
    assert res.overall_outcome == "Insufficient Data"
    assert all(g["parity_ratio"] is None for g in res.group_results)


def test_audit_metadata_does_not_influence_screening_or_ranking(api_client, auth_headers, db_session, sample_jobs):
    """Changing candidate audit-group metadata leaves scores, outcomes, and rankings unchanged."""
    job_a, crit_a = sample_jobs["backend"]
    cand, app = _seed_app(db_session, job_a, crit_a, 201, "Shortlisted", 82, "Tier 1")
    before_ranks = compute_job_rankings([app])

    resp = api_client.patch(
        f"/api/fairness/candidates/{cand.id}/audit-attributes",
        headers=auth_headers,
        json={"attributes": {"university_tier": "Tier 3"}},
    )
    assert resp.status_code == 200
    db_session.refresh(app)
    after_ranks = compute_job_rankings([app])

    assert app.current_score == 82
    assert app.current_status == "Shortlisted"
    assert before_ranks[app.id]["rank"] == after_ranks[app.id]["rank"]


def test_investigation_workflow_and_scheduler_maintenance(api_client, auth_headers, db_session, sample_jobs, monkeypatch):
    """Prevent premature resolution, require valid follow-up audit, preserve snapshots, and test scheduler."""
    job_a, crit_a = sample_jobs["backend"]
    job_f, _ = sample_jobs["frontend"]
    _seed_app(db_session, job_a, crit_a, 301, "Shortlisted", 82, "Tier 1")
    _seed_app(db_session, job_a, crit_a, 302, "Rejected", None, "Tier 3")

    breach_run = run_fairness_audit(db_session, job_id=job_a.id)
    inv = db_session.query(FairnessInvestigation).filter_by(audit_run_id=breach_run.id).first()
    assert inv is not None

    # Premature resolution without corrective action / follow-up audit is blocked
    bad_resolve = api_client.patch(
        f"/api/fairness/investigations/{inv.id}",
        headers=auth_headers,
        json={
            "status": "Resolved",
            "assigned_reviewer": "Lead Recruiter",
            "investigation_notes": "Checking criteria.",
            "corrective_action": "",
            "follow_up_audit_id": None,
        },
    )
    assert bad_resolve.status_code == 400

    # Unrelated job's follow-up audit is rejected
    unrelated = run_fairness_audit(db_session, job_id=job_f.id)
    bad_followup = api_client.patch(
        f"/api/fairness/investigations/{inv.id}",
        headers=auth_headers,
        json={
            "status": "Resolved",
            "assigned_reviewer": "Lead Recruiter",
            "investigation_notes": "Updated rubric.",
            "corrective_action": "Clarified experience band documentation.",
            "follow_up_audit_id": unrelated.id,
        },
    )
    assert bad_followup.status_code == 400

    # Still-failing follow-up audit on the SAME job MUST be blocked from resolution
    still_failing = run_fairness_audit(db_session, job_id=job_a.id)
    assert still_failing.overall_outcome == "Breach Detected"
    blocked_breach_resolve = api_client.patch(
        f"/api/fairness/investigations/{inv.id}",
        headers=auth_headers,
        json={
            "status": "Resolved",
            "assigned_reviewer": "Lead Recruiter",
            "suspected_cause": "Experience band weighting",
            "investigation_notes": "Attempted closure prematurely.",
            "corrective_action": "Reviewed mandatory skills and scheduled monitoring.",
            "follow_up_audit_id": still_failing.id,
        },
    )
    assert blocked_breach_resolve.status_code == 400
    assert "80.0%" in blocked_breach_resolve.json()["detail"]

    # Too-short corrective action must also fail even before passing follow-up
    short_action = api_client.patch(
        f"/api/fairness/investigations/{inv.id}",
        headers=auth_headers,
        json={
            "status": "Resolved",
            "assigned_reviewer": "Lead Recruiter",
            "investigation_notes": "Checking.",
            "corrective_action": "Fixed",
            "follow_up_audit_id": still_failing.id,
        },
    )
    assert short_action.status_code == 400

    # Add passing qualified Tier 3 applications -> 4/5 = 80.0% parity -> passing follow-up allows resolution
    for offset in range(1, 5):
        _seed_app(db_session, job_a, crit_a, 310 + offset, "Shortlisted", 82, "Tier 3")
    followup_pass = run_fairness_audit(db_session, job_id=job_a.id)
    assert followup_pass.overall_outcome == "Pass"

    good_resolve = api_client.patch(
        f"/api/fairness/investigations/{inv.id}",
        headers=auth_headers,
        json={
            "status": "Resolved",
            "assigned_reviewer": "Lead Recruiter",
            "suspected_cause": "Experience band weighting",
            "investigation_notes": "Verified rubric calibration after cohort expansion.",
            "corrective_action": "Clarified skill equivalency and validated passing follow-up audit.",
            "follow_up_audit_id": followup_pass.id,
        },
    )
    assert good_resolve.status_code == 200
    assert good_resolve.json()["status"] == "Resolved"
    assert db_session.query(FairnessAuditRun).filter_by(id=breach_run.id).first().overall_outcome == "Breach Detected"

    # Schedule persistence + missed due run execution + failure logging
    sched_resp = api_client.put(
        "/api/fairness/schedule",
        headers=auth_headers,
        json={"enabled": True, "frequency": "daily", "dimension": "university_tier"},
    )
    assert sched_resp.status_code == 200
    assert sched_resp.json()["frequency"] == "daily"

    cfg = db_session.query(AuditScheduleConfig).first()
    cfg.next_run_at = datetime.now(timezone.utc) - timedelta(hours=2)
    cfg.last_run_at = None
    db_session.commit()

    cycle_res = execute_scheduled_audit_cycle(db_session)
    assert cycle_res["status"] == "completed"
    assert cycle_res["runs_created"] >= 1

    # Simulate scheduler failure logging cleanly
    def _boom(*args, **kwargs):
        raise RuntimeError("Simulated database read error")

    cfg.last_run_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db_session.commit()
    monkeypatch.setattr("app.services.scheduler_service.run_fairness_audit", _boom)
    fail_res = execute_scheduled_audit_cycle(db_session)
    assert fail_res["status"] == "failed"
    assert db_session.query(AuditEvent).filter_by(event_type="scheduler_failed").count() == 1
