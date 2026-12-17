"""Deterministic candidate screening engine for HireSense.

Evaluates a parsed resume against a job opening's active criteria snapshot:
1. Routes unreadable or low-confidence (< 0.60) resumes to Manual review first.
2. Routes resumes missing essential screening inputs to Manual review.
3. Rejects candidates confirmed missing mandatory skills.
4. Scores remaining candidates using non-overlapping experience bands.
5. Shortlists if score >= threshold and location or remote rules pass; otherwise waitlists.
Demographic attributes and university names are never used as screening inputs.
"""

from dataclasses import dataclass

from app.models.job import Job, JobCriteriaVersion
from app.services.resume_parser import SKILL_ALIASES

PARSING_CONFIDENCE_CUTOFF = 0.6

CITY_ALIASES = {
    "bengaluru": "bengaluru",
    "bangalore": "bengaluru",
    "hyderabad": "hyderabad",
    "pune": "pune",
    "chennai": "chennai",
    "mumbai": "mumbai",
    "delhi": "delhi",
    "new delhi": "delhi",
    "noida": "noida",
    "gurugram": "gurugram",
    "gurgaon": "gurugram",
    "kolkata": "kolkata",
}


@dataclass
class ScreeningOutcome:
    decision: str  # "Shortlisted" | "Waitlisted" | "Rejected" | "Manual review"
    decision_type: str  # "short" | "wait" | "reject" | "review"
    score: int | None
    threshold_used: int
    matched_skills: list[str]
    missing_skills: list[str]
    experience_years_used: float | None
    experience_band_label: str | None
    location_matched: bool | None
    remote_eligible_used: bool
    explanation: str


def _normalize_skill(skill: str) -> str:
    cleaned = skill.strip().lower()
    canonical = SKILL_ALIASES.get(cleaned, cleaned)
    return canonical.lower()


def _normalize_city(location: str | None) -> str:
    if not location:
        return ""
    primary_part = location.split(",")[0].strip().lower()
    return CITY_ALIASES.get(primary_part, primary_part)


def locations_match(candidate_location: str | None, job_location: str) -> bool:
    cand_city = _normalize_city(candidate_location)
    job_city = _normalize_city(job_location)
    if not cand_city or not job_city:
        return False
    return cand_city == job_city


def _match_experience_band(
    experience_years: float,
    experience_bands: list[dict],
) -> tuple[str, int]:
    """Match experience years against half-open [min, max) bands and return (label, score)."""
    ordered = sorted(experience_bands, key=lambda b: float(b["min_years"]))
    for band in ordered:
        min_y = float(band["min_years"])
        max_y = band.get("max_years")
        # Open-ended top bands use >= min_y; bounded bands use [min_y, max_y).
        if max_y is None:
            if experience_years >= min_y:
                return band["label"], int(band["score"])
        else:
            if min_y <= experience_years < float(max_y):
                return band["label"], int(band["score"])

    # Fallback if a bounded top band ends right below candidate experience or below minimum.
    if ordered:
        highest = ordered[-1]
        if highest.get("max_years") is not None and experience_years >= float(highest["max_years"]):
            return highest["label"], int(highest["score"])
        lowest = ordered[0]
        if experience_years < float(lowest["min_years"]):
            return f"Below {lowest['label']}", 0

    return "Unmatched band", 0


def evaluate_application(
    *,
    parsing_status: str,
    parsing_confidence: float,
    parsing_reasons: list[str],
    skills: list[str],
    experience_years: float | None,
    location: str | None,
    job: Job,
    criteria: JobCriteriaVersion,
) -> ScreeningOutcome:
    """
    Deterministic screening pipeline using only job-relevant parsed resume fields.
    Demographic attributes are never collected or used as screening inputs.
    """
    threshold = int(criteria.screening_threshold)
    mandatory = list(criteria.mandatory_skills or [])
    criteria_location = getattr(criteria, "job_location", None) or job.location
    criteria_remote = getattr(criteria, "remote_eligible", None)
    remote_eligible = bool(job.remote_eligible) if criteria_remote is None else bool(criteria_remote)

    # Check parsing quality before screening.
    # If the resume could not be read properly, send it for manual review
    # instead of rejecting a potentially qualified candidate.
    if parsing_status == "failed" or parsing_confidence < PARSING_CONFIDENCE_CUTOFF:
        reason_detail = "; ".join(parsing_reasons) if parsing_reasons else "Low extraction confidence"
        return ScreeningOutcome(
            decision="Manual review",
            decision_type="review",
            score=None,
            threshold_used=threshold,
            matched_skills=[],
            missing_skills=[],
            experience_years_used=experience_years,
            experience_band_label=None,
            location_matched=None,
            remote_eligible_used=remote_eligible,
            explanation=(
                f"Routed to manual review before screening because parsing confidence "
                f"({parsing_confidence:.2f}) is below the 0.60 threshold. ({reason_detail})"
            ),
        )

    # Verify essential fields (experience, skills, and city for on-site jobs) are extracted.
    missing_essential: list[str] = []
    if experience_years is None:
        missing_essential.append("experience duration")
    if len(skills) == 0:
        missing_essential.append("skills list")
    if not remote_eligible and not (location and location.strip()):
        missing_essential.append("candidate location (required for on-site role)")

    if missing_essential:
        return ScreeningOutcome(
            decision="Manual review",
            decision_type="review",
            score=None,
            threshold_used=threshold,
            matched_skills=[],
            missing_skills=[],
            experience_years_used=experience_years,
            experience_band_label=None,
            location_matched=None,
            remote_eligible_used=remote_eligible,
            explanation=(
                "Routed to manual review because essential screening information could not be "
                f"reliably extracted: {', '.join(missing_essential)}."
            ),
        )

    # Check whether the candidate has all mandatory skills required for the selected job opening.
    candidate_skill_keys = {_normalize_skill(s) for s in skills}
    matched_skills: list[str] = []
    missing_skills: list[str] = []
    for req in mandatory:
        if _normalize_skill(req) in candidate_skill_keys:
            matched_skills.append(req)
        else:
            missing_skills.append(req)

    loc_match = locations_match(location, criteria_location)

    if missing_skills:
        return ScreeningOutcome(
            decision="Rejected",
            decision_type="reject",
            score=None,
            threshold_used=threshold,
            matched_skills=matched_skills,
            missing_skills=missing_skills,
            experience_years_used=experience_years,
            experience_band_label=None,
            location_matched=loc_match if location else False,
            remote_eligible_used=remote_eligible,
            explanation=(
                f"Rejected under criteria v{criteria.version_number}: missing mandatory skill(s) "
                f"{', '.join(missing_skills)}."
            ),
        )

    # Calculate candidate score from configured experience bands.
    band_label, score = _match_experience_band(
        float(experience_years),
        list(criteria.experience_bands or []),
    )

    # Compare score against screening threshold and evaluate location / remote permission.
    if score >= threshold:
        if loc_match:
            return ScreeningOutcome(
                decision="Shortlisted",
                decision_type="short",
                score=score,
                threshold_used=threshold,
                matched_skills=matched_skills,
                missing_skills=[],
                experience_years_used=experience_years,
                experience_band_label=band_label,
                location_matched=True,
                remote_eligible_used=remote_eligible,
                explanation=(
                    f"Shortlisted under criteria v{criteria.version_number}: score {score}/100 "
                    f"meets threshold {threshold}/100 (band '{band_label}' for {experience_years} yrs), "
                    f"all mandatory skills matched, and location ({location}) matches {criteria_location}."
                ),
            )

        if remote_eligible:
            return ScreeningOutcome(
                decision="Shortlisted",
                decision_type="short",
                score=score,
                threshold_used=threshold,
                matched_skills=matched_skills,
                missing_skills=[],
                experience_years_used=experience_years,
                experience_band_label=band_label,
                location_matched=False,
                remote_eligible_used=True,
                explanation=(
                    f"Shortlisted under criteria v{criteria.version_number}: score {score}/100 "
                    f"meets threshold {threshold}/100 (band '{band_label}' for {experience_years} yrs), "
                    f"all mandatory skills matched, and role permits remote work."
                ),
            )

        return ScreeningOutcome(
            decision="Waitlisted",
            decision_type="wait",
            score=score,
            threshold_used=threshold,
            matched_skills=matched_skills,
            missing_skills=[],
            experience_years_used=experience_years,
            experience_band_label=band_label,
            location_matched=False,
            remote_eligible_used=False,
            explanation=(
                f"Waitlisted under criteria v{criteria.version_number}: score {score}/100 meets "
                f"threshold {threshold}/100, but candidate location ({location}) does not match "
                f"{criteria_location} and remote work is disabled."
            ),
        )

    return ScreeningOutcome(
        decision="Waitlisted",
        decision_type="wait",
        score=score,
        threshold_used=threshold,
        matched_skills=matched_skills,
        missing_skills=[],
        experience_years_used=experience_years,
        experience_band_label=band_label,
        location_matched=loc_match if location else False,
        remote_eligible_used=remote_eligible,
        explanation=(
            f"Waitlisted under criteria v{criteria.version_number}: score {score}/100 "
            f"(band '{band_label}' for {experience_years} yrs) is below the screening threshold "
            f"of {threshold}/100."
        ),
    )
