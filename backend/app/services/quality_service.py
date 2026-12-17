"""White-box testing, Control Flow Graph (CFG), cyclomatic complexity,
coverage analysis, and parsing reliability reporting service for HireSense.

Executes the local Pytest + Coverage.py suite in an isolated temporary directory,
never altering live recruitment records or acceptance criteria.
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import BASE_DIR, DATA_DIR
from app.models.candidate import Application

# Persist generated quality reports alongside application data when DATA_DIR differs from BASE_DIR,
# while still loading a bundled report if none has been written to DATA_DIR yet.
REPORT_FILE = DATA_DIR / "quality_report.json"
BUNDLED_REPORT_FILE = BASE_DIR / "quality_report.json"
HISTORICAL_PARSING_BASELINE_PCT = 71.0
HISTORICAL_PARSING_FAILURE_BASELINE_PCT = 29.0
TEST_TIMEOUT_SECONDS = 90

_test_run_lock = threading.Lock()
_run_state = {
    "status": "idle",  # "idle" | "running" | "completed" | "failed"
    "started_at": None,
    "finished_at": None,
    "error": None,
}

# Exact Control Flow Graph derived directly from evaluate_application()
# in app/services/screening_engine.py (lines 100-280).
CFG_NODES = [
    {"id": "N1", "label": "Start evaluate_application", "kind": "start", "line": 100, "x": 420, "y": 38},
    {"id": "N2", "label": "parsing_status == 'failed'?", "kind": "decision", "line": 124, "x": 420, "y": 108},
    {"id": "N3", "label": "parsing_confidence < 0.60?", "kind": "decision", "line": 124, "x": 420, "y": 178},
    {"id": "R1", "label": "Return Manual review (Parse/Confidence)", "kind": "terminal", "line": 126, "x": 740, "y": 143},
    {"id": "N4", "label": "experience_years is None?", "kind": "decision", "line": 145, "x": 420, "y": 248},
    {"id": "N5", "label": "Add missing: experience", "kind": "process", "line": 146, "x": 650, "y": 248},
    {"id": "N6", "label": "len(skills) == 0?", "kind": "decision", "line": 147, "x": 420, "y": 318},
    {"id": "N7", "label": "Add missing: skills", "kind": "process", "line": 148, "x": 650, "y": 318},
    {"id": "N8", "label": "not remote_eligible?", "kind": "decision", "line": 149, "x": 420, "y": 388},
    {"id": "N9", "label": "location blank or None?", "kind": "decision", "line": 149, "x": 640, "y": 388},
    {"id": "N10", "label": "Add missing: location", "kind": "process", "line": 150, "x": 850, "y": 388},
    {"id": "N11", "label": "missing_essential non-empty?", "kind": "decision", "line": 152, "x": 420, "y": 462},
    {"id": "R2", "label": "Return Manual review (Missing Essential)", "kind": "terminal", "line": 153, "x": 740, "y": 462},
    {"id": "N12", "label": "Loop: next req in mandatory?", "kind": "decision", "line": 174, "x": 420, "y": 538},
    {"id": "N13", "label": "Skill req in candidate skills?", "kind": "decision", "line": 175, "x": 180, "y": 538},
    {"id": "N13T", "label": "Append matched_skills", "kind": "process", "line": 176, "x": 95, "y": 465},
    {"id": "N13F", "label": "Append missing_skills", "kind": "process", "line": 178, "x": 95, "y": 612},
    {"id": "N14", "label": "missing_skills non-empty?", "kind": "decision", "line": 182, "x": 420, "y": 620},
    {"id": "R3", "label": "Return Rejected (Missing Skills)", "kind": "terminal", "line": 183, "x": 740, "y": 620},
    {"id": "N15", "label": "Band score >= threshold?", "kind": "decision", "line": 207, "x": 420, "y": 700},
    {"id": "N16", "label": "loc_match is True?", "kind": "decision", "line": 208, "x": 270, "y": 780},
    {"id": "R4", "label": "Return Shortlisted (Local)", "kind": "terminal", "line": 209, "x": 120, "y": 865},
    {"id": "N17", "label": "remote_eligible is True?", "kind": "decision", "line": 227, "x": 470, "y": 780},
    {"id": "R5", "label": "Return Shortlisted (Remote)", "kind": "terminal", "line": 228, "x": 380, "y": 865},
    {"id": "R6", "label": "Return Waitlisted (Location Mismatch)", "kind": "terminal", "line": 246, "x": 605, "y": 865},
    {"id": "R7", "label": "Return Waitlisted (Score < Threshold)", "kind": "terminal", "line": 264, "x": 790, "y": 780},
    {"id": "END", "label": "End (Return ScreeningOutcome)", "kind": "end", "line": 280, "x": 470, "y": 945},
]

CFG_EDGES = [
    {"id": "E1", "from": "N1", "to": "N2", "label": ""},
    {"id": "E2", "from": "N2", "to": "R1", "label": "True"},
    {"id": "E3", "from": "N2", "to": "N3", "label": "False"},
    {"id": "E4", "from": "N3", "to": "R1", "label": "True"},
    {"id": "E5", "from": "N3", "to": "N4", "label": "False"},
    {"id": "E6", "from": "N4", "to": "N5", "label": "True"},
    {"id": "E7", "from": "N4", "to": "N6", "label": "False"},
    {"id": "E8", "from": "N5", "to": "N6", "label": ""},
    {"id": "E9", "from": "N6", "to": "N7", "label": "True"},
    {"id": "E10", "from": "N6", "to": "N8", "label": "False"},
    {"id": "E11", "from": "N7", "to": "N8", "label": ""},
    {"id": "E12", "from": "N8", "to": "N9", "label": "True"},
    {"id": "E13", "from": "N8", "to": "N11", "label": "False"},
    {"id": "E14", "from": "N9", "to": "N10", "label": "True"},
    {"id": "E15", "from": "N9", "to": "N11", "label": "False"},
    {"id": "E16", "from": "N10", "to": "N11", "label": ""},
    {"id": "E17", "from": "N11", "to": "R2", "label": "True"},
    {"id": "E18", "from": "N11", "to": "N12", "label": "False"},
    {"id": "E19", "from": "N12", "to": "N13", "label": "True"},
    {"id": "E20", "from": "N12", "to": "N14", "label": "False"},
    {"id": "E21", "from": "N13", "to": "N13T", "label": "True"},
    {"id": "E22", "from": "N13", "to": "N13F", "label": "False"},
    {"id": "E23", "from": "N13T", "to": "N12", "label": ""},
    {"id": "E24", "from": "N13F", "to": "N12", "label": ""},
    {"id": "E25", "from": "N14", "to": "R3", "label": "True"},
    {"id": "E26", "from": "N14", "to": "N15", "label": "False"},
    {"id": "E27", "from": "N15", "to": "N16", "label": "True"},
    {"id": "E28", "from": "N15", "to": "R7", "label": "False"},
    {"id": "E29", "from": "N16", "to": "R4", "label": "True"},
    {"id": "E30", "from": "N16", "to": "N17", "label": "False"},
    {"id": "E31", "from": "N17", "to": "R5", "label": "True"},
    {"id": "E32", "from": "N17", "to": "R6", "label": "False"},
    {"id": "E33", "from": "R1", "to": "END", "label": ""},
    {"id": "E34", "from": "R2", "to": "END", "label": ""},
    {"id": "E35", "from": "R3", "to": "END", "label": ""},
    {"id": "E36", "from": "R4", "to": "END", "label": ""},
    {"id": "E37", "from": "R5", "to": "END", "label": ""},
    {"id": "E38", "from": "R6", "to": "END", "label": ""},
    {"id": "E39", "from": "R7", "to": "END", "label": ""},
]

# Feasible linearly independent execution basis set covering all 39 CFG edges.
# Note: Raw graph V(G) = 14 includes 1 correlated infeasible constraint (taking N5/N7/N10 always forces N11 -> R2).
INDEPENDENT_PATHS = [
    {
        "path_id": "P1",
        "title": "Parsing Failed -> Manual Review",
        "nodes": ["N1", "N2", "R1", "END"],
        "conditions": "parsing_status == 'failed'",
        "expected_outcome": "Manual review",
        "test_name": "test_parsing_failure_routes_to_manual_review",
    },
    {
        "path_id": "P2",
        "title": "Low Parsing Confidence (< 0.60) -> Manual Review",
        "nodes": ["N1", "N2", "N3", "R1", "END"],
        "conditions": "parsing_status != 'failed' AND parsing_confidence < 0.60",
        "expected_outcome": "Manual review",
        "test_name": "test_low_confidence_routes_to_manual_review_before_rejection",
    },
    {
        "path_id": "P3",
        "title": "Missing Experience (Remote Job) -> Manual Review",
        "nodes": ["N1", "N2", "N3", "N4", "N5", "N6", "N8", "N11", "R2", "END"],
        "conditions": "confidence >= 0.60, experience_years is None, skills present, remote_eligible=True",
        "expected_outcome": "Manual review (experience gap)",
        "test_name": "test_missing_essential_fields_route_to_manual_review",
    },
    {
        "path_id": "P4",
        "title": "Missing Experience & Empty Skills -> Manual Review",
        "nodes": ["N1", "N2", "N3", "N4", "N5", "N6", "N7", "N8", "N11", "R2", "END"],
        "conditions": "confidence >= 0.60, experience_years is None, skills == [], remote_eligible=True",
        "expected_outcome": "Manual review (experience & skills gaps)",
        "test_name": "test_missing_essential_fields_route_to_manual_review",
    },
    {
        "path_id": "P5",
        "title": "Empty Skills Only (Remote Job) -> Manual Review",
        "nodes": ["N1", "N2", "N3", "N4", "N6", "N7", "N8", "N11", "R2", "END"],
        "conditions": "confidence >= 0.60, experience present, skills == [], remote_eligible=True",
        "expected_outcome": "Manual review (skills gap)",
        "test_name": "test_missing_essential_fields_route_to_manual_review",
    },
    {
        "path_id": "P6",
        "title": "On-Site Missing Location -> Manual Review",
        "nodes": ["N1", "N2", "N3", "N4", "N6", "N8", "N9", "N10", "N11", "R2", "END"],
        "conditions": "confidence >= 0.60, remote_eligible=False AND location is None/blank",
        "expected_outcome": "Manual review (location gap)",
        "test_name": "test_missing_essential_fields_route_to_manual_review",
    },
    {
        "path_id": "P7",
        "title": "On-Site Missing Experience (With Location) -> Manual Review",
        "nodes": ["N1", "N2", "N3", "N4", "N5", "N6", "N8", "N9", "N11", "R2", "END"],
        "conditions": "confidence >= 0.60, experience_years is None, skills & city present, remote_eligible=False",
        "expected_outcome": "Manual review (experience gap, covers N9->N11)",
        "test_name": "test_missing_essential_fields_route_to_manual_review",
    },
    {
        "path_id": "P8",
        "title": "No Mandatory Skills Configured -> Shortlisted",
        "nodes": ["N1", "N2", "N3", "N4", "N6", "N8", "N9", "N11", "N12", "N14", "N15", "N16", "R4", "END"],
        "conditions": "confidence >= 0.60, mandatory_skills == [], score >= threshold, local city matches",
        "expected_outcome": "Shortlisted",
        "test_name": "test_shortlist_when_no_mandatory_skills_configured",
    },
    {
        "path_id": "P9",
        "title": "Mandatory Skills Match + Local Match -> Shortlisted",
        "nodes": ["N1", "N2", "N3", "N4", "N6", "N8", "N9", "N11", "N12", "N13", "N13T", "N12", "N14", "N15", "N16", "R4", "END"],
        "conditions": "confidence >= 0.60, all mandatory skills matched, score >= threshold, local city matches",
        "expected_outcome": "Shortlisted",
        "test_name": "test_shortlist_local_candidate",
    },
    {
        "path_id": "P10",
        "title": "Mandatory Skill Missing -> Rejected",
        "nodes": ["N1", "N2", "N3", "N4", "N6", "N8", "N9", "N11", "N12", "N13", "N13F", "N12", "N14", "R3", "END"],
        "conditions": "confidence >= 0.60, essential fields present, mandatory skill missing",
        "expected_outcome": "Rejected",
        "test_name": "test_missing_mandatory_skills_rejects_candidate",
    },
    {
        "path_id": "P11",
        "title": "Skills Match + Score < Threshold -> Waitlisted",
        "nodes": ["N1", "N2", "N3", "N4", "N6", "N8", "N9", "N11", "N12", "N13", "N13T", "N12", "N14", "N15", "R7", "END"],
        "conditions": "confidence >= 0.60, mandatory skills matched, experience band score < threshold",
        "expected_outcome": "Waitlisted (below threshold)",
        "test_name": "test_waitlist_below_threshold",
    },
    {
        "path_id": "P12",
        "title": "Location Mismatch + Remote Allowed -> Shortlisted",
        "nodes": ["N1", "N2", "N3", "N4", "N6", "N8", "N11", "N12", "N13", "N13T", "N12", "N14", "N15", "N16", "N17", "R5", "END"],
        "conditions": "confidence >= 0.60, skills matched, score >= threshold, location mismatch, remote_eligible=True",
        "expected_outcome": "Shortlisted (Remote)",
        "test_name": "test_shortlist_remote_candidate_on_location_mismatch",
    },
    {
        "path_id": "P13",
        "title": "Location Mismatch + On-Site Only -> Waitlisted",
        "nodes": ["N1", "N2", "N3", "N4", "N6", "N8", "N9", "N11", "N12", "N13", "N13T", "N12", "N14", "N15", "N16", "N17", "R6", "END"],
        "conditions": "confidence >= 0.60, skills matched, score >= threshold, location mismatch, remote_eligible=False",
        "expected_outcome": "Waitlisted (Location Mismatch)",
        "test_name": "test_waitlist_location_mismatch_when_remote_disallowed",
    },
]

TEST_METADATA = {
    "test_auth_login_invalid_credentials_and_protected_routes": ("Authentication", "Valid login, invalid credentials & 401 guard", "Valid JWT issued; wrong password and unauthenticated callers return 401"),
    "test_persistence_manual_review_rescreen_and_criteria_versioning": ("Persistence & Review", "Manual review rescreening & immutable criteria v2", "Criteria v2 stored without altering v1; review log & audit events persist"),
    "test_fairness_parity_thresholds_and_edge_cases": ("Fairness Engine", "Exact 80% pass, <80% breach & queue exclusions", "Exact 0.80 passes; <0.80 flags Breach + auto INV; pending/undeclared excluded"),
    "test_fairness_zero_shortlisted_small_sample_and_precision": ("Fairness Engine", "Single group, small-sample breach & empty cohort", "Single declared group yields Insufficient Data; <5 group still flags valid breach"),
    "test_fairness_all_zero_selection_insufficient_data": ("Fairness Engine", "Zero shortlisted across all groups", "Parity ratios stay None and outcome is Insufficient Data"),
    "test_audit_metadata_does_not_influence_screening_or_ranking": ("Fairness Isolation", "Audit metadata invariance on scores & ranking", "Changing university_tier leaves screening score, outcome & rank unchanged"),
    "test_investigation_workflow_and_scheduler_maintenance": ("Governance & Scheduler", "Breach investigation rules, snapshots & missed cron recovery", "Premature resolve blocked; valid follow-up audit resolves; missed schedule runs & logs failure"),
    "test_job_specific_and_bulk_resume_upload": ("Resume Intake", "Job-specific bulk upload & screening", "All valid resumes parsed and screened deterministically"),
    "test_smart_intake_explicit_alias_and_inferred_roles": ("Smart Intake", "Explicit match, role alias match & inferred staging", "Explicit/alias roles auto-screened; inferred/blank staged pending without rejection"),
    "test_duplicate_prevention_cross_mode_and_multi_job_candidate": ("Intake Integrity", "Cross-mode duplicate block & multi-job candidate", "Same job duplicate blocked across intake modes; second job creates 2nd app on 1 candidate"),
    "test_closed_job_upload_rejected_and_email_regex_validation": ("Validation", "Closed job rejection & invalid email guard", "Closed job returns 400; malformed email not falsely extracted"),
    "test_parse_valid_txt_resume": ("Resume Parser", "Valid TXT resume extraction", "Name, email, phone, skills, experience & location extracted with >=0.90 confidence"),
    "test_parse_valid_pdf_resume": ("Resume Parser", "Valid PDF resume extraction", "PyPDF extracts embedded text cleanly with >=0.85 confidence"),
    "test_parse_valid_docx_resume": ("Resume Parser", "Valid DOCX resume including tables", "Paragraphs & table cells parsed cleanly"),
    "test_parse_empty_and_corrupted_resumes_never_silent_fail": ("Parsing Safety", "Empty, corrupted TXT/PDF/DOCX & scanned PDF", "Status marked 'failed' (0.0 confidence) with failure reasons, never discarded"),
    "test_parse_low_confidence_and_missing_important_fields": ("Parsing Safety", "Sparse resume low-confidence extraction (<0.60)", "Marked 'low_confidence' with itemized missing field reasons"),
    "test_unsupported_extension_and_oversized_upload_blocked_by_api": ("File Validation", "Unsupported extension, 0-byte & >5 MB guard", "Unsafe uploads blocked with descriptive validation messages"),
    "test_unreadable_pdf_upload_routed_to_manual_review_not_rejected": ("Parsing Safety", "Unreadable scanned PDF upload handling", "Application routed to Manual review rather than silent rejection"),
    "test_shortlist_local_candidate": ("Screening Engine", "Local city match above threshold", "Decision is Shortlisted with local match flag"),
    "test_shortlist_remote_candidate_on_location_mismatch": ("Screening Engine", "Non-local match when remote is enabled", "Decision is Shortlisted noting remote eligibility"),
    "test_waitlist_location_mismatch_when_remote_disallowed": ("Screening Engine", "Location mismatch on on-site vacancy", "Decision is Waitlisted due to non-matching location"),
    "test_waitlist_below_threshold": ("Screening Engine", "Experience band score below screening threshold", "Decision is Waitlisted with numeric gap explanation"),
    "test_exact_score_threshold_boundary": ("Screening Engine", "Exact boundary: score == threshold", "Candidate is Shortlisted when score equals threshold"),
    "test_missing_mandatory_skills_rejects_candidate": ("Screening Engine", "Missing mandatory technical skills", "Decision is Rejected listing exact missing skills"),
    "test_low_confidence_routes_to_manual_review_before_rejection": ("Screening Engine", "Low confidence (<0.60) overrides skill rejection", "Routed to Manual review before checking mandatory skills"),
    "test_parsing_failure_routes_to_manual_review": ("Screening Engine", "Failed resume parse overrides automatic rejection", "Routed to Manual review preserving failure reasons"),
    "test_exact_parsing_confidence_threshold_boundary": ("Screening Engine", "Exact boundary: confidence == 0.60", "Proceeds through automated screening"),
    "test_missing_essential_fields_route_to_manual_review": ("Screening Engine", "Missing experience, skills or on-site location", "Routed to Manual review enumerating missing fields"),
    "test_experience_band_half_open_boundaries_and_edge_cases": ("Screening Engine", "Experience band [min, max) boundaries & gap fallback", "Exact boundaries map to correct band; gaps return Unmatched/Below labels"),
    "test_locations_match_and_edge_cases": ("Screening Engine", "City alias normalization & empty inputs", "Bangalore/Bengaluru normalized; empty/Remote handled cleanly"),
    "test_deterministic_ranking_and_tie_breaking": ("Ranking Engine", "Job rank, Not Ranked exclusion & tie-breaking", "Rejected/Review show Not Ranked; ties broken deterministically"),
    "test_identical_job_inputs_produce_identical_outcomes": ("Screening Engine", "Deterministic reproducibility across skill order", "Identical inputs yield identical score, decision & band"),
    "test_shortlist_when_no_mandatory_skills_configured": ("Screening Engine", "Role without mandatory skills configured", "Shortlists when threshold and location rules pass"),
    "test_datetime_utc_helpers_and_api_serialization": ("Timezone Consistency", "UTC ISO-8601 serialization & local date boundaries", "All API timestamps include +00:00 and IST/UTC conversions align"),
    "test_audit_trail_search_investigation_links_and_filtered_csv": ("Audit Trail", "Investigation ref linking, search filters & CSV export", "Search matches AUD-/INV- codes and CSV respects active filters"),
    "test_csv_formula_injection_and_audit_columns_and_unfiltered_export": ("CSV Export Safety", "Spreadsheet formula protection & full filtered export", "Dangerous =/+/-/@ prefixes escaped cleanly and Audit/Application/Inv IDs populated"),
    "test_cfg_line_references_match_source_code": ("White-Box Verification", "CFG line references aligned with screening_engine.py", "Every CFG node points accurately to its corresponding statement line"),
    "test_dashboard_summary_endpoint_returns_ist_dates_and_float_parsing_pct": ("Dashboard Summary", "IST activity buckets & 1-decimal parsing rate", "GET /api/dashboard/summary returns float parsing pct and IST activity labels"),
    "test_ranking_isolation_for_same_candidate_across_applications": ("Ranking Engine", "Application-specific experience isolation across sibling applications", "Tie-break ranking & explanations read each application's screening record independently"),
    "test_criteria_versioning_for_location_and_remote_changes": ("Criteria Versioning", "Location & remote eligibility snapshots vs unrelated job edits", "Location/remote changes create new immutable criteria snapshots; description edits do not"),
    "test_manual_verification_does_not_inflate_automated_parsing_reliability": ("Parsing Reliability", "Original automated parse separation from human recovery", "Manual rescreening preserves original parser metrics and increments verified recovery count separately"),
}


def compute_cfg_metadata() -> dict:
    """Calculate Cyclomatic Complexity dynamically from the real CFG nodes and edges."""
    n = len(CFG_NODES)
    e = len(CFG_EDGES)
    p = 1
    decision_nodes = sum(1 for node in CFG_NODES if node["kind"] == "decision")
    vg_graph = e - n + 2 * p
    vg_decision = decision_nodes + 1

    return {
        "function_name": "evaluate_application",
        "source_file": "backend/app/services/screening_engine.py",
        "nodes": CFG_NODES,
        "edges": CFG_EDGES,
        "metrics": {
            "nodes_count": n,
            "edges_count": e,
            "connected_components": p,
            "decision_nodes_count": decision_nodes,
            "cyclomatic_complexity": vg_graph,
            "decision_method_complexity": vg_decision,
            "formula": f"V(G) = E - N + 2P = {e} - {n} + 2({p}) = {vg_graph}",
            "decision_formula": f"V(G) = D + 1 = {decision_nodes} + 1 = {vg_decision}",
            "basis_paths_count": len(INDEPENDENT_PATHS),
            "basis_discrepancy_note": (
                "Raw CFG cyclomatic complexity is V(G) = 14, whereas the runtime-feasible linearly "
                "independent basis set contains 13 paths covering all 39 edges (E1–E39). Boundary-value "
                "tests that share an identical CFG route are excluded from basis path counting; the "
                "1-path difference arises because taking N5, N7, or N10 populates missing_essential "
                "and deterministically forces N11 -> R2 rather than N11 -> N12."
            ),
            "short_circuit_note": (
                "Compound conditions (`parsing_status == 'failed' or parsing_confidence < 0.60` and "
                "`not remote_eligible and not (location and location.strip())`) are modeled as sequential "
                "binary decision nodes reflecting Python short-circuit evaluation."
            ),
        },
    }


def _enrich_paths(tests_by_name: dict[str, dict]) -> list[dict]:
    enriched = []
    for path in INDEPENDENT_PATHS:
        test_case = tests_by_name.get(path["test_name"])
        actual_status = test_case["status"] if test_case else "not_tested"
        actual_result = (
            f"Verified by {path['test_name']} ({test_case['duration_ms']} ms)"
            if test_case and actual_status == "passed"
            else (test_case.get("actual_result") if test_case else "Run automated test suite to verify path execution.")
        )
        enriched.append(
            {
                **path,
                "status": actual_status,
                "actual_result": actual_result,
            }
        )
    return enriched


def compute_parsing_reliability(db: Session) -> dict:
    """Measure automated resume parsing reliability separately from manual recovery.

    Automated pass/failure/low-confidence counts always evaluate the original
    automated parser result preserved on each application rather than post-review
    human verification updates.
    """
    apps = db.query(Application).all()
    total_apps = len(apps)
    passed_conf = 0
    low_conf = 0
    failed_parses = 0
    manual_review_count = 0
    manually_verified_count = 0

    for app in apps:
        orig_conf = (
            app.original_parsing_confidence
            if app.original_parsing_confidence is not None
            else app.parsing_confidence
        )
        orig_status = app.original_parsing_status or app.parsing_status

        if orig_status == "failed":
            failed_parses += 1
        elif orig_status == "low_confidence" or (orig_status != "verified" and orig_conf < 0.60):
            low_conf += 1
        elif orig_status != "verified" and orig_conf >= 0.60:
            passed_conf += 1

        if app.current_status == "Manual review":
            manual_review_count += 1
        if bool(getattr(app, "manual_verified", False)) or app.parsing_status == "verified":
            manually_verified_count += 1

    pass_rate_pct = round((passed_conf / total_apps) * 100, 1) if total_apps else 0.0

    return {
        "total_resumes_processed": total_apps,
        "confidence_pass_count": passed_conf,
        "confidence_pass_rate_pct": pass_rate_pct,
        "low_confidence_count": low_conf,
        "recorded_parsing_failures": failed_parses,
        "manual_review_count": manual_review_count,
        "manually_verified_count": manually_verified_count,
        "historical_baseline_pct": HISTORICAL_PARSING_BASELINE_PCT,
        "historical_failure_baseline_pct": HISTORICAL_PARSING_FAILURE_BASELINE_PCT,
        "measurement_note": (
            "Measured pass rate reflects only original automated parses reaching the deterministic >= 0.60 "
            "parsing-confidence cutoff and excludes human-assisted manual verification recovery. "
            "It is not directly equivalent to the historical case study's 71% extraction accuracy baseline."
        ),
    }


def load_saved_report(db: Session) -> dict:
    """Return latest persisted test/coverage report alongside real CFG and DB parsing metrics."""
    cfg = compute_cfg_metadata()
    parsing = compute_parsing_reliability(db)

    report_path = (
        REPORT_FILE
        if REPORT_FILE.exists()
        else (BUNDLED_REPORT_FILE if BUNDLED_REPORT_FILE.exists() else None)
    )
    if report_path is not None:
        try:
            saved = json.loads(report_path.read_text(encoding="utf-8"))
            tests_by_name = {tc["name"]: tc for tc in saved.get("test_cases", [])}
            saved["cfg"] = cfg
            saved["independent_paths"] = _enrich_paths(tests_by_name)
            saved["parsing_reliability"] = parsing
            saved["run_state"] = dict(_run_state)
            return saved
        except (OSError, json.JSONDecodeError):
            pass

    return {
        "status": "not_tested",
        "executed_at": None,
        "duration_seconds": None,
        "triggered_by": None,
        "summary": {
            "total_tests": 0,
            "passed": 0,
            "failed": 0,
            "skipped": 0,
            "statement_coverage_pct": None,
            "branch_coverage_pct": None,
            "screening_statement_pct": None,
            "screening_branch_pct": None,
            "cyclomatic_complexity": cfg["metrics"]["cyclomatic_complexity"],
        },
        "module_coverage": [],
        "test_cases": [],
        "cfg": cfg,
        "independent_paths": _enrich_paths({}),
        "parsing_reliability": parsing,
        "run_state": dict(_run_state),
    }


def run_automated_test_suite(db: Session, *, triggered_by: str) -> dict:
    """
    Execute the fixed local pytest + coverage.py suite in an isolated temporary directory
    with strict locking and timeout controls. Never accepts arbitrary shell commands.
    """
    if not _test_run_lock.acquire(blocking=False):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Automated test suite execution is already in progress. Please wait for it to finish.",
        )

    _run_state["status"] = "running"
    _run_state["started_at"] = datetime.now(timezone.utc).isoformat()
    _run_state["error"] = None

    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="hiresense_quality_run_") as tmp:
            tmp_path = Path(tmp)
            cov_data_file = tmp_path / ".coverage"
            junit_xml = tmp_path / "junit.xml"
            cov_json = tmp_path / "coverage.json"

            env = os.environ.copy()
            env["COVERAGE_FILE"] = str(cov_data_file)
            env["PYTHONPATH"] = str(BASE_DIR)
            # Always isolate hosted test runs from hosted config, secrets, and storage paths.
            env["HIRESENSE_HOSTED"] = "false"
            env.pop("HIRESENSE_DATA_DIR", None)
            env["HIRESENSE_DATABASE_URL"] = f"sqlite:///{tmp_path / 'isolated_quality.db'}"
            env["HIRESENSE_UPLOAD_DIR"] = str(tmp_path / "isolated_uploads")
            env["HIRESENSE_SECRET_KEY"] = "hiresense-isolated-test-runner-key-32-chars"
            env["HIRESENSE_DEMO_EMAIL"] = "recruiter@example.com"
            env["HIRESENSE_DEMO_PASSWORD"] = "hiresense-isolated-test-pass"

            test_cmd = [
                sys.executable,
                "-m",
                "coverage",
                "run",
                "--rcfile=.coveragerc",
                "-m",
                "pytest",
                "tests",
                f"--junitxml={junit_xml}",
                "-v",
            ]
            proc = subprocess.run(
                test_cmd,
                cwd=str(BASE_DIR),
                env=env,
                capture_output=True,
                text=True,
                timeout=TEST_TIMEOUT_SECONDS,
            )

            cov_cmd = [
                sys.executable,
                "-m",
                "coverage",
                "json",
                "--rcfile=.coveragerc",
                "-o",
                str(cov_json),
            ]
            cov_proc = subprocess.run(
                cov_cmd,
                cwd=str(BASE_DIR),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )

            if not junit_xml.exists() or not cov_json.exists():
                err_msg = (proc.stderr or proc.stdout or cov_proc.stderr or "Test execution did not produce output files.").strip()
                _run_state["status"] = "failed"
                _run_state["finished_at"] = datetime.now(timezone.utc).isoformat()
                _run_state["error"] = err_msg[:800]
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Automated test run failed to generate reports: {err_msg[:300]}",
                )

            test_cases = _parse_junit_cases(junit_xml)
            cov_parsed = _parse_coverage_json(cov_json)

        duration_s = round(time.monotonic() - started, 2)
        passed = sum(1 for t in test_cases if t["status"] == "passed")
        failed = sum(1 for t in test_cases if t["status"] in ("failed", "error"))
        skipped = sum(1 for t in test_cases if t["status"] == "skipped")

        cfg = compute_cfg_metadata()
        tests_by_name = {t["name"]: t for t in test_cases}
        executed_at = datetime.now(timezone.utc).isoformat()

        report = {
            "status": "passed" if failed == 0 and len(test_cases) > 0 else "failed",
            "executed_at": executed_at,
            "duration_seconds": duration_s,
            "triggered_by": triggered_by,
            "summary": {
                "total_tests": len(test_cases),
                "passed": passed,
                "failed": failed,
                "skipped": skipped,
                "statement_coverage_pct": cov_parsed["statement_pct"],
                "branch_coverage_pct": cov_parsed["branch_pct"],
                "screening_statement_pct": cov_parsed["screening_statement_pct"],
                "screening_branch_pct": cov_parsed["screening_branch_pct"],
                "total_statements": cov_parsed["total_statements"],
                "covered_statements": cov_parsed["covered_statements"],
                "total_branches": cov_parsed["total_branches"],
                "covered_branches": cov_parsed["covered_branches"],
                "cyclomatic_complexity": cfg["metrics"]["cyclomatic_complexity"],
            },
            "module_coverage": cov_parsed["modules"],
            "test_cases": test_cases,
            "cfg": cfg,
            "independent_paths": _enrich_paths(tests_by_name),
            "parsing_reliability": compute_parsing_reliability(db),
        }

        REPORT_FILE.write_text(json.dumps(report, indent=2), encoding="utf-8")
        _run_state["status"] = "completed"
        _run_state["finished_at"] = executed_at
        _run_state["error"] = None

        report["run_state"] = dict(_run_state)
        return report

    except subprocess.TimeoutExpired:
        _run_state["status"] = "failed"
        _run_state["finished_at"] = datetime.now(timezone.utc).isoformat()
        _run_state["error"] = f"Test suite execution exceeded {TEST_TIMEOUT_SECONDS}s timeout."
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=_run_state["error"],
        )
    finally:
        _test_run_lock.release()


def _parse_junit_cases(junit_xml: Path) -> list[dict]:
    tree = ET.parse(junit_xml)
    root = tree.getroot()
    cases: list[dict] = []
    idx = 1

    for elem in root.iter("testcase"):
        name = elem.attrib.get("name", f"test_{idx}")
        classname = elem.attrib.get("classname", "")
        duration_ms = round(float(elem.attrib.get("time", "0") or 0) * 1000, 1)

        failure = elem.find("failure")
        error = elem.find("error")
        skipped = elem.find("skipped")

        if failure is not None or error is not None:
            status_str = "failed"
            node = failure if failure is not None else error
            actual = (node.attrib.get("message") or node.text or "Assertion failed").strip()[:280]
        elif skipped is not None:
            status_str = "skipped"
            actual = (skipped.attrib.get("message") or "Skipped").strip()[:200]
        else:
            status_str = "passed"
            actual = "Assertions passed as expected."

        meta = TEST_METADATA.get(
            name,
            (classname.split(".")[-1], name.replace("_", " ").capitalize(), "Expected assertion outcome passed"),
        )
        cases.append(
            {
                "test_id": f"TC-{idx:03d}",
                "name": name,
                "file": classname,
                "module": meta[0],
                "scenario": meta[1],
                "expected_result": meta[2],
                "actual_result": actual,
                "status": status_str,
                "duration_ms": duration_ms,
            }
        )
        idx += 1

    return cases


def _parse_coverage_json(cov_json: Path) -> dict:
    raw = json.loads(cov_json.read_text(encoding="utf-8"))
    totals = raw.get("totals", {})

    num_stmts = int(totals.get("num_statements", 0))
    cov_stmts = int(totals.get("covered_lines", 0))
    num_branches = int(totals.get("num_branches", 0))
    cov_branches = int(totals.get("covered_branches", 0))

    stmt_pct = round((cov_stmts / num_stmts) * 100, 2) if num_stmts else 0.0
    branch_pct = round((cov_branches / num_branches) * 100, 2) if num_branches else 0.0

    modules = []
    screening_stmt_pct = None
    screening_branch_pct = None

    for file_path, info in sorted(raw.get("files", {}).items()):
        summary = info.get("summary", {})
        f_stmts = int(summary.get("num_statements", 0))
        if f_stmts == 0:
            continue
        f_cov_stmts = int(summary.get("covered_lines", 0))
        f_branches = int(summary.get("num_branches", 0))
        f_cov_branches = int(summary.get("covered_branches", 0))

        f_stmt_pct = round((f_cov_stmts / f_stmts) * 100, 2) if f_stmts else 100.0
        f_branch_pct = round((f_cov_branches / f_branches) * 100, 2) if f_branches else None
        missing_lines = list(info.get("missing_lines", []))
        missing_branches = [f"{a}->{b}" for a, b in info.get("missing_branches", [])]
        uncovered_statements = max(0, f_stmts - f_cov_stmts)
        uncovered_branches = max(0, f_branches - f_cov_branches)

        norm_path = file_path.replace("\\", "/")
        if norm_path.endswith("services/screening_engine.py"):
            screening_stmt_pct = f_stmt_pct
            screening_branch_pct = f_branch_pct

        modules.append(
            {
                "module": norm_path,
                "statements": f_stmts,
                "covered_statements": f_cov_stmts,
                "uncovered_statements": uncovered_statements,
                "statement_pct": f_stmt_pct,
                "branches": f_branches,
                "covered_branches": f_cov_branches,
                "uncovered_branches": uncovered_branches,
                "branch_pct": f_branch_pct,
                "uncovered_lines_count": len(missing_lines),
                "uncovered_branches_count": len(missing_branches),
                "missing_lines": missing_lines,
                "missing_branches": missing_branches,
                "is_core_screening": norm_path.endswith("services/screening_engine.py"),
            }
        )

    # Order core screening first, then highest relevance modules
    modules.sort(key=lambda m: (0 if m["is_core_screening"] else 1, -m["statements"]))

    return {
        "total_statements": num_stmts,
        "covered_statements": cov_stmts,
        "statement_pct": stmt_pct,
        "total_branches": num_branches,
        "covered_branches": cov_branches,
        "branch_pct": branch_pct,
        "screening_statement_pct": screening_stmt_pct,
        "screening_branch_pct": screening_branch_pct,
        "modules": modules,
    }
