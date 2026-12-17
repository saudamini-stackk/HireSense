"""Deterministic job-wise candidate ranking and explanation builder.

Computes per-job ordinal positions strictly for eligible, scored applications
(Shortlisted and Waitlisted). Rejected and Manual review records receive 'Not Ranked'.
Never reads candidate names or audit-group metadata during ordering.
"""

from datetime import datetime, timezone

from app.models.candidate import Application

_MIN_UTC = datetime.min.replace(tzinfo=timezone.utc)

STATUS_PRIORITY = {
    "Shortlisted": 1,
    "Waitlisted": 2,
    "Manual review": 3,
    "Rejected": 4,
}

RANKABLE_STATUSES = {"Shortlisted", "Waitlisted"}


def _sort_timestamp(dt: datetime | None) -> datetime:
    if dt is None:
        return _MIN_UTC
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_application_experience_years(app: Application) -> float | None:
    """Resolve experience years strictly from the application's own records.

    Using the application's latest applicable screening record prevents edits on
    one application from altering tie-break rankings or explanations on sibling
    applications belonging to the same candidate.
    """
    records = list(getattr(app, "screening_records", None) or [])
    if records:
        current_ver = getattr(app, "current_criteria_version", None)
        applicable = (
            [r for r in records if getattr(r, "criteria_version_number", None) == current_ver]
            if current_ver is not None
            else []
        )
        pool = applicable or records
        latest = max(
            pool,
            key=lambda r: (_sort_timestamp(getattr(r, "created_at", None)), getattr(r, "id", 0) or 0),
        )
        if getattr(latest, "experience_years_used", None) is not None:
            return float(latest.experience_years_used)
        return getattr(app, "parsed_experience_years", None)

    parsed_exp = getattr(app, "parsed_experience_years", None)
    if parsed_exp is not None:
        return float(parsed_exp)
    cand = getattr(app, "candidate", None)
    if cand and getattr(cand, "experience_years", None) is not None:
        return float(cand.experience_years)
    return None


def compute_job_rankings(applications: list[Application]) -> dict[int, dict]:
    """
    Compute deterministic per-job rankings for eligible, scored applications only.
    - Rejected and Manual review applications are marked "Not ranked" (rank=None).
    - Shortlisted applicants rank ahead of Waitlisted applicants.
    - Equal screening scores within the same status are deterministically tie-broken by:
        1. Higher extracted experience years
        2. Earlier application timestamp
        3. Application code ascending
    - Demographic fields, names, and university names are never used.
    """
    by_job: dict[int, list[Application]] = {}
    for app in applications:
        by_job.setdefault(app.job_id, []).append(app)

    result: dict[int, dict] = {}
    for job_apps in by_job.values():
        eligible = [
            a
            for a in job_apps
            if a.current_status in RANKABLE_STATUSES and a.current_score is not None
        ]
        ineligible = [
            a
            for a in job_apps
            if not (a.current_status in RANKABLE_STATUSES and a.current_score is not None)
        ]

        # Place Shortlisted ahead of Waitlisted, then sort by score, experience, timestamp, and code.
        ordered = sorted(
            eligible,
            key=lambda a: (
                STATUS_PRIORITY.get(a.current_status, 9),
                -(a.current_score if a.current_score is not None else -1),
                -(
                    exp_years
                    if (exp_years := get_application_experience_years(a)) is not None
                    else -1.0
                ),
                a.applied_at,
                a.application_code,
            ),
        )

        score_counts: dict[tuple[str, int], int] = {}
        for a in ordered:
            key = (a.current_status, int(a.current_score))
            score_counts[key] = score_counts.get(key, 0) + 1

        total_ranked = len(ordered)
        for idx, a in enumerate(ordered, start=1):
            key = (a.current_status, int(a.current_score))
            is_tied = score_counts[key] > 1
            app_exp = get_application_experience_years(a)
            exp_val = f"{app_exp} yrs" if app_exp is not None else "n/a"
            tie_note = (
                f"Equal screening score ({a.current_score}/100); tie-break position #{idx} "
                f"determined by experience ({exp_val}) and application timestamp."
                if is_tied
                else None
            )
            result[a.id] = {
                "rank": idx,
                "rank_display": f"#{idx}",
                "is_ranked": True,
                "total_in_job": len(job_apps),
                "total_ranked_in_job": total_ranked,
                "is_tied": is_tied,
                "tie_note": tie_note,
            }

        for a in ineligible:
            result[a.id] = {
                "rank": None,
                "rank_display": "Not Ranked",
                "is_ranked": False,
                "total_in_job": len(job_apps),
                "total_ranked_in_job": total_ranked,
                "is_tied": False,
                "tie_note": None,
            }

    return result


def build_comparison_explanation(
    app_a: Application,
    app_b: Application,
    rank_info_a: dict,
    rank_info_b: dict,
) -> tuple[str, bool, str | None]:
    """Explain why one candidate ranks above another and flag criteria version differences."""
    ver_a = app_a.current_criteria_version
    ver_b = app_b.current_criteria_version
    different_versions = ver_a != ver_b
    disclosure = (
        f"Limitation disclosure: {app_a.candidate.candidate_code} was evaluated under criteria "
        f"v{ver_a}, whereas {app_b.candidate.candidate_code} was evaluated under criteria v{ver_b}. "
        "Scores and thresholds across different criteria versions may not be directly equivalent."
        if different_versions
        else None
    )

    rank_a = rank_info_a["rank"]
    rank_b = rank_info_b["rank"]

    if rank_a is None and rank_b is None:
        explanation = (
            f"Neither {app_a.candidate.candidate_code} ({app_a.current_status}) nor "
            f"{app_b.candidate.candidate_code} ({app_b.current_status}) is ranked because only "
            "eligible, scored applications participate in job-wise ranking."
        )
        return explanation, different_versions, disclosure

    if rank_a is None or rank_b is None:
        ranked, unranked = (app_a, app_b) if rank_a is not None else (app_b, app_a)
        r_rank = rank_a if rank_a is not None else rank_b
        explanation = (
            f"{ranked.candidate.candidate_code} ({ranked.candidate.full_name}) holds Rank #{r_rank} "
            f"({ranked.current_status}, {ranked.current_score}/100), whereas "
            f"{unranked.candidate.candidate_code} ({unranked.candidate.full_name}) is Not ranked "
            f"due to '{unranked.current_status}' status."
        )
        return explanation, different_versions, disclosure

    if rank_a == rank_b:
        return "Both selections reference the same application.", different_versions, disclosure

    # Explain ranking differences step-by-step: status priority -> score -> experience -> timestamp.
    higher, lower = (app_a, app_b) if rank_a < rank_b else (app_b, app_a)
    h_code = higher.candidate.candidate_code
    l_code = lower.candidate.candidate_code

    if higher.current_status != lower.current_status:
        explanation = (
            f"{h_code} ({higher.candidate.full_name}) ranks higher than {l_code} "
            f"({lower.candidate.full_name}) because {h_code} achieved '{higher.current_status}' "
            f"status while {l_code} is '{lower.current_status}'."
        )
    elif (higher.current_score or -1) != (lower.current_score or -1):
        explanation = (
            f"{h_code} ({higher.candidate.full_name}) ranks above {l_code} "
            f"({lower.candidate.full_name}) due to a higher experience-band screening score "
            f"({higher.current_score}/100 vs. {lower.current_score}/100)."
        )
    else:
        h_exp = get_application_experience_years(higher)
        l_exp = get_application_experience_years(lower)
        if h_exp != l_exp:
            explanation = (
                f"{h_code} and {l_code} achieved equal screening scores ({higher.current_score}/100); "
                f"{h_code} takes the higher tie-break position on total experience ({h_exp} yrs vs. {l_exp} yrs)."
            )
        else:
            explanation = (
                f"{h_code} and {l_code} achieved equal screening scores ({higher.current_score}/100) "
                f"and experience ({h_exp} yrs); {h_code} takes the tie-break position by earlier application timestamp."
            )

    return explanation, different_versions, disclosure
