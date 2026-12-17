from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.services.ranking_service import compute_job_rankings
from app.services.screening_engine import (
    evaluate_application,
    locations_match,
    _match_experience_band,
)


def _job(location="Bengaluru, IN", remote_eligible=False):
    return SimpleNamespace(id=1, location=location, remote_eligible=remote_eligible)


def _criteria(
    threshold=75,
    mandatory_skills=None,
    bands=None,
    version=1,
):
    return SimpleNamespace(
        version_number=version,
        screening_threshold=threshold,
        mandatory_skills=mandatory_skills if mandatory_skills is not None else ["React", "JavaScript"],
        experience_bands=bands
        if bands is not None
        else [
            {"label": "0–2 years", "min_years": 0.0, "max_years": 2.0, "score": 60},
            {"label": "2–5 years", "min_years": 2.0, "max_years": 5.0, "score": 82},
            {"label": "5+ years", "min_years": 5.0, "max_years": None, "score": 94},
        ],
    )


def test_shortlist_local_candidate():
    """WB-08: Score >= threshold with matching city shortlists candidate."""
    outcome = evaluate_application(
        parsing_status="parsed",
        parsing_confidence=0.92,
        parsing_reasons=[],
        skills=["React", "JavaScript", "CSS"],
        experience_years=3.5,
        location="Bangalore",
        job=_job("Bengaluru, IN", remote_eligible=False),
        criteria=_criteria(),
    )
    assert outcome.decision == "Shortlisted"
    assert outcome.decision_type == "short"
    assert outcome.score == 82
    assert outcome.location_matched is True


def test_shortlist_remote_candidate_on_location_mismatch():
    """WB-09: Score >= threshold with non-matching city shortlists when remote_eligible=True."""
    outcome = evaluate_application(
        parsing_status="parsed",
        parsing_confidence=0.90,
        parsing_reasons=[],
        skills=["React", "JavaScript"],
        experience_years=6.0,
        location="Jaipur, IN",
        job=_job("Bengaluru, IN", remote_eligible=True),
        criteria=_criteria(),
    )
    assert outcome.decision == "Shortlisted"
    assert outcome.decision_type == "short"
    assert outcome.score == 94
    assert outcome.location_matched is False
    assert "permits remote work" in outcome.explanation.lower()


def test_waitlist_location_mismatch_when_remote_disallowed():
    """WB-10: Score >= threshold without city match waitlists when remote_eligible=False."""
    outcome = evaluate_application(
        parsing_status="parsed",
        parsing_confidence=0.90,
        parsing_reasons=[],
        skills=["React", "JavaScript"],
        experience_years=4.0,
        location="Pune, IN",
        job=_job("Bengaluru, IN", remote_eligible=False),
        criteria=_criteria(),
    )
    assert outcome.decision == "Waitlisted"
    assert outcome.decision_type == "wait"
    assert outcome.score == 82
    assert "does not match" in outcome.explanation.lower()


def test_waitlist_below_threshold():
    """WB-06: Score strictly below screening threshold waitlists candidate."""
    outcome = evaluate_application(
        parsing_status="parsed",
        parsing_confidence=0.90,
        parsing_reasons=[],
        skills=["React", "JavaScript"],
        experience_years=1.5,  # 0-2 band -> 60 < 75
        location="Bengaluru, IN",
        job=_job("Bengaluru, IN", remote_eligible=False),
        criteria=_criteria(threshold=75),
    )
    assert outcome.decision == "Waitlisted"
    assert outcome.score == 60
    assert "below the screening threshold" in outcome.explanation.lower()


def test_exact_score_threshold_boundary():
    """WB-07: Score exactly equal to screening threshold shortlists candidate."""
    outcome = evaluate_application(
        parsing_status="parsed",
        parsing_confidence=0.90,
        parsing_reasons=[],
        skills=["React", "JavaScript"],
        experience_years=3.0,  # band score 82
        location="Bengaluru, IN",
        job=_job("Bengaluru, IN", remote_eligible=False),
        criteria=_criteria(threshold=82),
    )
    assert outcome.decision == "Shortlisted"
    assert outcome.score == 82


def test_missing_mandatory_skills_rejects_candidate():
    """WB-04: High-confidence parse with missing mandatory skills rejects with exact missing list."""
    outcome = evaluate_application(
        parsing_status="parsed",
        parsing_confidence=0.95,
        parsing_reasons=[],
        skills=["React"],
        experience_years=4.0,
        location="Bengaluru, IN",
        job=_job("Bengaluru, IN", remote_eligible=False),
        criteria=_criteria(mandatory_skills=["React", "JavaScript"]),
    )
    assert outcome.decision == "Rejected"
    assert outcome.decision_type == "reject"
    assert outcome.score is None
    assert outcome.missing_skills == ["JavaScript"]
    assert "JavaScript" in outcome.explanation


def test_low_confidence_routes_to_manual_review_before_rejection():
    """WB-02: Parsing confidence < 0.60 triggers Manual review even if mandatory skills appear missing."""
    outcome = evaluate_application(
        parsing_status="parsed",
        parsing_confidence=0.59,
        parsing_reasons=["Short text"],
        skills=["HTML"],  # Would fail mandatory skills if screened directly
        experience_years=3.0,
        location="Bengaluru, IN",
        job=_job("Bengaluru, IN", remote_eligible=False),
        criteria=_criteria(mandatory_skills=["React", "JavaScript"]),
    )
    assert outcome.decision == "Manual review"
    assert outcome.decision_type == "review"
    assert outcome.score is None
    assert outcome.missing_skills == []


def test_parsing_failure_routes_to_manual_review():
    """WB-01: parsing_status='failed' always routes to Manual review."""
    outcome = evaluate_application(
        parsing_status="failed",
        parsing_confidence=0.0,
        parsing_reasons=["Corrupted PDF stream"],
        skills=[],
        experience_years=None,
        location=None,
        job=_job("Bengaluru, IN", remote_eligible=False),
        criteria=_criteria(),
    )
    assert outcome.decision == "Manual review"
    assert "Corrupted PDF stream" in outcome.explanation


def test_exact_parsing_confidence_threshold_boundary():
    """WB-03: parsing_confidence == 0.60 proceeds to automated screening."""
    outcome = evaluate_application(
        parsing_status="parsed",
        parsing_confidence=0.60,
        parsing_reasons=[],
        skills=["React", "JavaScript"],
        experience_years=3.0,
        location="Bengaluru, IN",
        job=_job("Bengaluru, IN", remote_eligible=False),
        criteria=_criteria(),
    )
    assert outcome.decision == "Shortlisted"
    assert outcome.score == 82


def test_missing_essential_fields_route_to_manual_review():
    """Verify each distinct missing-essential combination (P3–P7) routes cleanly to Manual review."""
    # P3: Missing experience only on remote role
    p3 = evaluate_application(
        parsing_status="parsed", parsing_confidence=0.75, parsing_reasons=[],
        skills=["React"], experience_years=None, location=None,
        job=_job("Bengaluru, IN", remote_eligible=True), criteria=_criteria(),
    )
    assert p3.decision == "Manual review" and "experience duration" in p3.explanation

    # P4: Missing experience + empty skills on remote role
    p4 = evaluate_application(
        parsing_status="parsed", parsing_confidence=0.75, parsing_reasons=[],
        skills=[], experience_years=None, location=None,
        job=_job("Bengaluru, IN", remote_eligible=True), criteria=_criteria(),
    )
    assert p4.decision == "Manual review" and "skills list" in p4.explanation

    # P5: Empty skills only on remote role
    p5 = evaluate_application(
        parsing_status="parsed", parsing_confidence=0.75, parsing_reasons=[],
        skills=[], experience_years=3.0, location=None,
        job=_job("Bengaluru, IN", remote_eligible=True), criteria=_criteria(),
    )
    assert p5.decision == "Manual review" and "skills list" in p5.explanation

    # P6: On-site missing location only
    p6 = evaluate_application(
        parsing_status="parsed", parsing_confidence=0.75, parsing_reasons=[],
        skills=["React"], experience_years=3.0, location=None,
        job=_job("Bengaluru, IN", remote_eligible=False), criteria=_criteria(),
    )
    assert p6.decision == "Manual review" and "candidate location" in p6.explanation

    # P7: On-site missing experience while location and skills are present
    p7 = evaluate_application(
        parsing_status="parsed", parsing_confidence=0.75, parsing_reasons=[],
        skills=["React"], experience_years=None, location="Bengaluru, IN",
        job=_job("Bengaluru, IN", remote_eligible=False), criteria=_criteria(),
    )
    assert p7.decision == "Manual review" and "experience duration" in p7.explanation


def test_experience_band_half_open_boundaries_and_edge_cases():
    """Verify [min, max) boundaries, fallback highest band, and empty band config."""
    bands = [
        {"label": "0–2 years", "min_years": 0.0, "max_years": 2.0, "score": 60},
        {"label": "2–5 years", "min_years": 2.0, "max_years": 5.0, "score": 80},
        {"label": "5+ years", "min_years": 5.0, "max_years": None, "score": 95},
    ]
    assert _match_experience_band(0.0, bands) == ("0–2 years", 60)
    assert _match_experience_band(1.99, bands) == ("0–2 years", 60)
    assert _match_experience_band(2.0, bands) == ("2–5 years", 80)
    assert _match_experience_band(4.99, bands) == ("2–5 years", 80)
    assert _match_experience_band(5.0, bands) == ("5+ years", 95)
    # Fallback when capped band misses an unusually high value
    capped = [{"label": "0–2 years", "min_years": 0.0, "max_years": 2.0, "score": 60}]
    assert _match_experience_band(8.0, capped) == ("0–2 years", 60)
    assert _match_experience_band(3.0, []) == ("Unmatched band", 0)
    # Above minimum only band where experience_years < min_y (open-ended & finite)
    above_min = [{"label": "2–5 years", "min_years": 2.0, "max_years": 5.0, "score": 80}]
    assert _match_experience_band(1.0, above_min) == ("Below 2–5 years", 0)
    open_above = [{"label": "5+ years", "min_years": 5.0, "max_years": None, "score": 95}]
    assert _match_experience_band(3.0, open_above) == ("Below 5+ years", 0)
    # Gap between finite bands yields Unmatched band
    gapped = [
        {"label": "0–2 years", "min_years": 0.0, "max_years": 2.0, "score": 60},
        {"label": "4–6 years", "min_years": 4.0, "max_years": 6.0, "score": 85},
    ]
    assert _match_experience_band(3.0, gapped) == ("Unmatched band", 0)


def test_shortlist_when_no_mandatory_skills_configured():
    """Verify screening works cleanly when criteria.mandatory_skills is empty."""
    outcome = evaluate_application(
        parsing_status="parsed",
        parsing_confidence=0.85,
        parsing_reasons=[],
        skills=["Python"],
        experience_years=3.0,
        location="Bengaluru, IN",
        job=_job("Bengaluru, IN", remote_eligible=False),
        criteria=_criteria(mandatory_skills=[]),
    )
    assert outcome.decision == "Shortlisted"
    assert outcome.matched_skills == []
    assert outcome.missing_skills == []


def test_locations_match_and_edge_cases():
    """Verify city alias normalization and missing location checks."""
    assert locations_match("Bangalore, Karnataka", "Bengaluru, IN") is True
    assert locations_match("Remote", "Bengaluru, IN") is False
    assert locations_match(None, "Bengaluru, IN") is False
    assert locations_match("Pune", "") is False


def test_deterministic_ranking_and_tie_breaking():
    """Verify Shortlisted > Waitlisted ordering, Not ranked exclusions, and experience/timestamp ties."""
    base_time = datetime(2026, 3, 1, 10, 0, tzinfo=timezone.utc)
    apps = [
        SimpleNamespace(
            id=1,
            job_id=10,
            application_code="APP-0001",
            current_status="Rejected",
            current_score=None,
            applied_at=base_time,
            candidate=SimpleNamespace(experience_years=6.0, audit_attributes={"university_tier": "Tier 1"}),
        ),
        SimpleNamespace(
            id=2,
            job_id=10,
            application_code="APP-0002",
            current_status="Manual review",
            current_score=None,
            applied_at=base_time,
            candidate=SimpleNamespace(experience_years=None, audit_attributes={"university_tier": "Tier 1"}),
        ),
        SimpleNamespace(
            id=3,
            job_id=10,
            application_code="APP-0003",
            current_status="Shortlisted",
            current_score=82,
            applied_at=base_time + timedelta(hours=2),
            candidate=SimpleNamespace(experience_years=3.0, audit_attributes={"university_tier": "Tier 3"}),
        ),
        SimpleNamespace(
            id=4,
            job_id=10,
            application_code="APP-0004",
            current_status="Shortlisted",
            current_score=82,
            applied_at=base_time + timedelta(hours=1),
            candidate=SimpleNamespace(experience_years=4.0, audit_attributes={"university_tier": "Tier 2"}),
        ),
        SimpleNamespace(
            id=5,
            job_id=10,
            application_code="APP-0005",
            current_status="Waitlisted",
            current_score=82,
            applied_at=base_time,
            candidate=SimpleNamespace(experience_years=5.0, audit_attributes={"university_tier": "Tier 1"}),
        ),
    ]
    ranks = compute_job_rankings(apps)
    assert ranks[4]["rank"] == 1  # Higher experience breaks 82 tie
    assert ranks[3]["rank"] == 2
    assert ranks[3]["is_tied"] is True
    assert ranks[5]["rank"] == 3  # Waitlisted ranks after Shortlisted even at same score
    assert ranks[1]["is_ranked"] is False and ranks[1]["rank_display"] == "Not Ranked"
    assert ranks[2]["is_ranked"] is False and ranks[2]["rank_display"] == "Not Ranked"


def test_identical_job_inputs_produce_identical_outcomes():
    """Verify screening determinism independent of irrelevant differences."""
    job = _job("Hyderabad, IN", remote_eligible=True)
    crit = _criteria(threshold=75, mandatory_skills=["React", "JavaScript"])
    first = evaluate_application(
        parsing_status="parsed",
        parsing_confidence=0.88,
        parsing_reasons=[],
        skills=["React", "JavaScript"],
        experience_years=3.2,
        location="Hyderabad, IN",
        job=job,
        criteria=crit,
    )
    second = evaluate_application(
        parsing_status="parsed",
        parsing_confidence=0.88,
        parsing_reasons=[],
        skills=["JavaScript", "React"],
        experience_years=3.2,
        location="Hyderabad, IN",
        job=job,
        criteria=crit,
    )
    assert first.decision == second.decision
    assert first.score == second.score
    assert first.experience_band_label == second.experience_band_label


def test_cfg_cyclomatic_complexity_and_basis_paths_consistent():
    """Verify CFG V(G) = E - N + 2P and confirm all basis paths are distinct, cover all 39 edges, and are linearly independent."""
    import fractions
    from app.services.quality_service import CFG_EDGES, INDEPENDENT_PATHS, compute_cfg_metadata

    cfg = compute_cfg_metadata()
    metrics = cfg["metrics"]
    assert (
        metrics["edges_count"] - metrics["nodes_count"] + 2 * metrics["connected_components"]
        == metrics["cyclomatic_complexity"]
    )
    assert metrics["cyclomatic_complexity"] == metrics["decision_method_complexity"]
    assert metrics["cyclomatic_complexity"] == 14
    assert len(INDEPENDENT_PATHS) == 13

    node_ids = {n["id"] for n in cfg["nodes"]}
    edge_pairs = [(e["from"], e["to"]) for e in CFG_EDGES]
    edge_idx = {pair: idx for idx, pair in enumerate(edge_pairs)}
    covered_edges = set()

    # Build path-edge incidence matrix over Q to confirm strict linear independence (no duplicate boundary routes)
    matrix = []
    for path in INDEPENDENT_PATHS:
        assert all(nid in node_ids for nid in path["nodes"])
        row = [fractions.Fraction(0)] * len(edge_pairs)
        for i in range(len(path["nodes"]) - 1):
            pair = (path["nodes"][i], path["nodes"][i + 1])
            assert pair in edge_idx
            covered_edges.add(pair)
            row[edge_idx[pair]] += 1
        matrix.append(row)

    # Every CFG edge must be traversed by at least one basis path
    assert covered_edges == set(edge_pairs)

    # Gaussian elimination rank check
    r = 0
    for c in range(len(edge_pairs)):
        piv = next((i for i in range(r, len(matrix)) if matrix[i][c] != 0), None)
        if piv is None:
            continue
        matrix[r], matrix[piv] = matrix[piv], matrix[r]
        for i in range(len(matrix)):
            if i != r and matrix[i][c] != 0:
                factor = matrix[i][c] / matrix[r][c]
                matrix[i] = [matrix[i][k] - factor * matrix[r][k] for k in range(len(edge_pairs))]
        r += 1
    assert r == len(INDEPENDENT_PATHS)


def test_cfg_line_references_match_source_code():
    """Confirm CFG node line references match actual decision statements in screening_engine.py."""
    from pathlib import Path
    from app.services.quality_service import CFG_NODES

    src_lines = (
        Path(__file__).resolve().parents[1] / "app" / "services" / "screening_engine.py"
    ).read_text(encoding="utf-8").splitlines()
    node_map = {n["id"]: n for n in CFG_NODES}

    assert "def evaluate_application" in src_lines[node_map["N1"]["line"] - 1]
    assert "parsing_confidence < PARSING_CONFIDENCE_CUTOFF" in src_lines[node_map["N2"]["line"] - 1]
    assert "if experience_years is None:" in src_lines[node_map["N4"]["line"] - 1]
    assert "if missing_skills:" in src_lines[node_map["N14"]["line"] - 1]
    assert "if score >= threshold:" in src_lines[node_map["N15"]["line"] - 1]
    assert "if remote_eligible:" in src_lines[node_map["N17"]["line"] - 1]


def test_ranking_isolation_for_same_candidate_across_applications(api_client, auth_headers, sample_jobs, db_session):
    """Updating experience on one application must not alter tie-break ranking of sibling applications."""
    backend_job, crit_be = sample_jobs["backend"]
    frontend_job, crit_fe = sample_jobs["frontend"]
    now = datetime.now(timezone.utc)

    from app.models.candidate import Application, Candidate, ScreeningRecord

    # Create Candidate A with 2 applications (Backend 3.0 yrs, Frontend 2.5 yrs), plus Candidate B on Backend (4.0 yrs)
    cand_multi = Candidate(
        candidate_code="CAND-T1",
        full_name="Multi Role Applicant",
        email="multi@example.com",
        location="Bengaluru, IN",
        skills=["Python", "FastAPI", "SQL", "React", "JavaScript"],
        experience_years=3.0,
        created_at=now,
        updated_at=now,
    )
    cand_peer = Candidate(
        candidate_code="CAND-T2",
        full_name="Peer Backend Applicant",
        email="peer@example.com",
        location="Hyderabad, IN",
        skills=["Python", "FastAPI", "SQL"],
        experience_years=4.0,
        created_at=now,
        updated_at=now,
    )
    db_session.add_all([cand_multi, cand_peer])
    db_session.flush()

    app_be_multi = Application(
        application_code="APP-T1",
        candidate_id=cand_multi.id,
        job_id=backend_job.id,
        original_filename="be_v1.txt",
        stored_filename="be_v1.txt",
        file_type="txt",
        file_size_bytes=100,
        file_hash="h_be_t1",
        extracted_text="Backend resume",
        parsed_experience_years=3.0,
        parsed_location="Hyderabad, IN",
        parsed_skills=["Python", "FastAPI", "SQL"],
        parsing_confidence=0.95,
        parsing_status="parsed",
        original_parsing_confidence=0.95,
        original_parsing_status="parsed",
        current_status="Shortlisted",
        current_status_type="short",
        current_score=82,
        current_criteria_version=1,
        applied_at=now - timedelta(hours=1),
        updated_at=now,
    )
    app_be_peer = Application(
        application_code="APP-T2",
        candidate_id=cand_peer.id,
        job_id=backend_job.id,
        original_filename="be_peer.txt",
        stored_filename="be_peer.txt",
        file_type="txt",
        file_size_bytes=100,
        file_hash="h_be_t2",
        extracted_text="Peer backend resume",
        parsed_experience_years=4.0,
        parsed_location="Hyderabad, IN",
        parsed_skills=["Python", "FastAPI", "SQL"],
        parsing_confidence=0.95,
        parsing_status="parsed",
        original_parsing_confidence=0.95,
        original_parsing_status="parsed",
        current_status="Shortlisted",
        current_status_type="short",
        current_score=82,
        current_criteria_version=1,
        applied_at=now,
        updated_at=now,
    )
    app_fe_multi = Application(
        application_code="APP-T3",
        candidate_id=cand_multi.id,
        job_id=frontend_job.id,
        original_filename="fe_v2.pdf",
        stored_filename="fe_v2.pdf",
        file_type="pdf",
        file_size_bytes=100,
        file_hash="h_fe_t3",
        extracted_text="",
        parsed_experience_years=None,
        parsed_location="Bengaluru, IN",
        parsed_skills=["React", "JavaScript"],
        parsing_confidence=0.40,
        parsing_status="low_confidence",
        original_parsing_confidence=0.40,
        original_parsing_status="low_confidence",
        current_status="Manual review",
        current_status_type="review",
        current_score=None,
        current_criteria_version=1,
        applied_at=now,
        updated_at=now,
    )
    db_session.add_all([app_be_multi, app_be_peer, app_fe_multi])
    db_session.flush()

    db_session.add_all([
        ScreeningRecord(
            application_id=app_be_multi.id,
            job_id=backend_job.id,
            criteria_version_id=crit_be.id,
            criteria_version_number=1,
            score=82,
            threshold_used=75,
            decision="Shortlisted",
            decision_type="short",
            matched_skills=["Python", "FastAPI", "SQL"],
            missing_skills=[],
            experience_years_used=3.0,
            experience_band_label="2–5 years",
            location_matched=True,
            remote_eligible_used=True,
            explanation="Shortlisted with 3.0 yrs backend experience.",
        ),
        ScreeningRecord(
            application_id=app_be_peer.id,
            job_id=backend_job.id,
            criteria_version_id=crit_be.id,
            criteria_version_number=1,
            score=82,
            threshold_used=75,
            decision="Shortlisted",
            decision_type="short",
            matched_skills=["Python", "FastAPI", "SQL"],
            missing_skills=[],
            experience_years_used=4.0,
            experience_band_label="2–5 years",
            location_matched=True,
            remote_eligible_used=True,
            explanation="Shortlisted with 4.0 yrs backend experience.",
        ),
        ScreeningRecord(
            application_id=app_fe_multi.id,
            job_id=frontend_job.id,
            criteria_version_id=crit_fe.id,
            criteria_version_number=1,
            score=None,
            threshold_used=75,
            decision="Manual review",
            decision_type="review",
            matched_skills=[],
            missing_skills=[],
            experience_years_used=None,
            explanation="Routed to manual review.",
        ),
    ])
    db_session.commit()

    # Verify peer (4.0 yrs) ranks #1 above multi-role (3.0 yrs) #2 on Backend
    before_cmp = api_client.get(
        f"/api/candidates/compare?app_a={app_be_multi.id}&app_b={app_be_peer.id}",
        headers=auth_headers,
    )
    assert before_cmp.status_code == 200
    assert before_cmp.json()["candidate_b"]["rank"] == 1
    assert before_cmp.json()["candidate_a"]["rank"] == 2
    assert before_cmp.json()["candidate_a"]["experience_years"] == 3.0

    # Manually update candidate's Frontend application to 7.0 yrs
    rescreen = api_client.post(
        f"/api/manual-review/{app_fe_multi.id}/rescreen",
        headers=auth_headers,
        json={
            "full_name": "Multi Role Applicant",
            "email": "multi@example.com",
            "phone": None,
            "location": "Bengaluru, IN",
            "skills": ["React", "JavaScript"],
            "experience_years": 7.0,
            "reviewer_notes": "Verified full-stack frontend tenure of 7 years.",
        },
    )
    assert rescreen.status_code == 200
    assert rescreen.json()["new_decision"] == "Shortlisted"

    # Sibling Backend application must still rank #2 (3.0 yrs vs peer's 4.0 yrs), unaffected by Frontend edit
    after_cmp = api_client.get(
        f"/api/candidates/compare?app_a={app_be_multi.id}&app_b={app_be_peer.id}",
        headers=auth_headers,
    )
    assert after_cmp.status_code == 200
    data = after_cmp.json()
    assert data["candidate_b"]["rank"] == 1
    assert data["candidate_a"]["rank"] == 2
    assert data["candidate_a"]["experience_years"] == 3.0
    assert "4.0 yrs vs. 3.0 yrs" in data["ranking_explanation"]
