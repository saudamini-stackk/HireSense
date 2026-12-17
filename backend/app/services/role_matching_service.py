"""Smart role matching module for bulk multi-role resume intake.

Detects explicit target-role declarations (such as Applied Position) and matches them
against active job titles or configurable aliases. Suggestions from inferred skill overlap
never auto-resolve or trigger screening without explicit recruiter confirmation.
"""

import re
from dataclasses import dataclass

from app.models.job import Job
from app.services.resume_parser import SKILL_ALIASES

# Configurable role aliases keyed by canonical job title (lowercase).
# Recruiters or instructors can extend this map cleanly without touching matching logic.
ROLE_ALIASES: dict[str, list[str]] = {
    "frontend developer": [
        "frontend engineer",
        "front-end developer",
        "front-end engineer",
        "front end developer",
        "ui developer",
        "react developer",
        "web frontend developer",
    ],
    "backend developer": [
        "backend engineer",
        "back-end developer",
        "back-end engineer",
        "back end developer",
        "python backend developer",
        "api developer",
        "fastapi developer",
    ],
    "data analyst": [
        "junior data analyst",
        "analytics analyst",
        "business data analyst",
        "bi analyst",
        "data analytics specialist",
    ],
    "software engineer": [
        "software developer",
        "sde",
        "sde-1",
        "swe",
        "full stack developer",
        "fullstack developer",
        "full-stack engineer",
    ],
    "qa automation engineer": [
        "qa engineer",
        "sdet",
        "test automation engineer",
        "automation test engineer",
        "quality assurance engineer",
    ],
}

# Only lines with explicit application-intent labels count as declared target roles.
# Current job titles (e.g. "Current Role: Senior Backend Developer") are intentionally excluded.
EXPLICIT_ROLE_PATTERN = re.compile(
    r"^(?:applied\s+position|position\s+applied(?:\s+for)?|target\s+role|desired\s+(?:position|role)|applying\s+for|role\s+applied)\s*[:\-]\s*(.+)$",
    re.IGNORECASE | re.MULTILINE,
)

CURRENT_TITLE_PREFIXES = (
    "current role",
    "current position",
    "present role",
    "present title",
    "current title",
)


@dataclass
class RoleMatchResult:
    declared_role: str | None
    suggested_job_id: int | None
    assigned_job_id: int | None
    assignment_status: str  # "Explicit Match" | "Suggested Match" | "Needs Confirmation" | "Unassigned"
    role_match_confidence: float
    evidence: str
    auto_resolved: bool


def extract_declared_role(text: str) -> str | None:
    """Extract only explicitly declared application intent from resume text."""
    if not text:
        return None
    for match in EXPLICIT_ROLE_PATTERN.finditer(text):
        raw_line = match.group(0).strip().lower()
        if any(raw_line.startswith(prefix) for prefix in CURRENT_TITLE_PREFIXES):
            continue
        value = " ".join(match.group(1).strip().split())
        if value:
            return value
    return None


def _normalize_role_text(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s/-]", " ", value.lower())
    return " ".join(cleaned.split())


def _normalize_skill(skill: str) -> str:
    cleaned = skill.strip().lower()
    return SKILL_ALIASES.get(cleaned, cleaned).lower()


def _job_aliases(job_title: str) -> list[str]:
    norm = _normalize_role_text(job_title)
    aliases = [norm]
    for alias in ROLE_ALIASES.get(norm, []):
        aliases.append(_normalize_role_text(alias))
    return aliases


def _match_declared_against_jobs(declared_role: str, jobs: list[Job]) -> list[tuple[Job, str]]:
    """Return matching jobs with match type ('exact' or 'alias'), handling compound declarations."""
    norm_declared = _normalize_role_text(declared_role)
    matches: list[tuple[Job, str]] = []
    seen_ids: set[int] = set()

    def add_match(job: Job, kind: str) -> None:
        if job.id not in seen_ids:
            seen_ids.add(job.id)
            matches.append((job, kind))

    # Build expanded candidates if compound separators like "/", "&", "or" are used
    raw_parts = [
        p.strip()
        for p in re.split(r"[/,&|]+|\b(?:or|and)\b", declared_role, flags=re.IGNORECASE)
        if p.strip()
    ]
    candidates_to_check = [norm_declared]
    if len(raw_parts) > 1:
        last_words = _normalize_role_text(raw_parts[-1]).split()
        trailing_noun = last_words[-1] if last_words and last_words[-1] in {"developer", "engineer", "analyst"} else ""
        for part in raw_parts:
            norm_part = _normalize_role_text(part)
            candidates_to_check.append(norm_part)
            if trailing_noun and trailing_noun not in norm_part.split():
                candidates_to_check.append(f"{norm_part} {trailing_noun}")

    for job in jobs:
        norm_title = _normalize_role_text(job.title)
        if norm_declared == norm_title:
            add_match(job, "exact")
            continue

        aliases = _job_aliases(job.title)
        if any(cand == norm_title or cand in aliases for cand in candidates_to_check):
            add_match(job, "alias")
            continue

        for alias in aliases:
            if len(alias) >= 4 and re.search(rf"\b{re.escape(alias)}\b", norm_declared):
                add_match(job, "alias")
                break

    return matches


def _score_inferred_suitability(
    extracted_text: str,
    extracted_skills: list[str],
    active_jobs: list[Job],
) -> list[tuple[Job, float, list[str], bool]]:
    """
    Score suitability against active jobs using mandatory skill overlap and title keywords.
    Never used to auto-resolve application intent; produces recruiter suggestions only.
    """
    cand_skills = {_normalize_skill(s) for s in extracted_skills}
    text_lower = (extracted_text or "").lower()
    scored: list[tuple[Job, float, list[str], bool]] = []

    for job in active_jobs:
        latest = (
            max(job.criteria_versions, key=lambda v: v.version_number)
            if job.criteria_versions
            else None
        )
        mandatory = list(latest.mandatory_skills or []) if latest else []
        matched = [req for req in mandatory if _normalize_skill(req) in cand_skills]

        skill_ratio = (len(matched) / len(mandatory)) if mandatory else 0.0
        keyword_hit = any(
            re.search(rf"\b{re.escape(alias)}\b", text_lower)
            for alias in _job_aliases(job.title)
        )

        # Weighted suitability indicator (0.0 to 1.0), kept strictly separate from screening score
        suitability = round(min(1.0, skill_ratio * 0.8 + (0.2 if keyword_hit else 0.0)), 2)
        if suitability > 0:
            scored.append((job, suitability, matched, keyword_hit))

    scored.sort(key=lambda item: (item[1], len(item[2])), reverse=True)
    return scored


def match_resume_to_role(
    *,
    extracted_text: str,
    extracted_skills: list[str],
    parsing_status: str,
    all_jobs: list[Job],
) -> RoleMatchResult:
    """
    Determine job assignment status for an uploaded resume:
      - Unambiguous explicit role declaration matching 1 active job -> Explicit Match (auto_resolved=True)
      - Conflicting/ambiguous/closed explicit declaration -> Needs Confirmation (auto_resolved=False)
      - No explicit declaration with clear skill/keyword fit -> Suggested Match (auto_resolved=False)
      - Ambiguous skill fit across multiple jobs -> Needs Confirmation (auto_resolved=False)
      - Failed parse or no identifiable fit -> Unassigned (auto_resolved=False)
    """
    active_jobs = [j for j in all_jobs if j.status == "active"]
    closed_jobs = [j for j in all_jobs if j.status != "active"]

    if parsing_status == "failed" or not (extracted_text or "").strip():
        return RoleMatchResult(
            declared_role=None,
            suggested_job_id=None,
            assigned_job_id=None,
            assignment_status="Unassigned",
            role_match_confidence=0.0,
            evidence="Resume text could not be extracted; recruiter assignment required.",
            auto_resolved=False,
        )

    declared_role = extract_declared_role(extracted_text)

    if declared_role:
        active_matches = _match_declared_against_jobs(declared_role, active_jobs)
        if len(active_matches) == 1:
            matched_job, match_kind = active_matches[0]
            conf = 1.0 if match_kind == "exact" else 0.95
            kind_label = "title" if match_kind == "exact" else "configured alias"
            return RoleMatchResult(
                declared_role=declared_role,
                suggested_job_id=matched_job.id,
                assigned_job_id=matched_job.id,
                assignment_status="Explicit Match",
                role_match_confidence=conf,
                evidence=(
                    f"Declared role '{declared_role}' unambiguously matched active opening "
                    f"{matched_job.job_code} ({matched_job.title}) via {kind_label}."
                ),
                auto_resolved=True,
            )

        if len(active_matches) > 1:
            names = ", ".join(f"{j.job_code} ({j.title})" for j, _ in active_matches)
            return RoleMatchResult(
                declared_role=declared_role,
                suggested_job_id=active_matches[0][0].id,
                assigned_job_id=None,
                assignment_status="Needs Confirmation",
                role_match_confidence=0.55,
                evidence=(
                    f"Declared role '{declared_role}' matched multiple active openings: {names}. "
                    "Recruiter confirmation required."
                ),
                auto_resolved=False,
            )

        closed_matches = _match_declared_against_jobs(declared_role, closed_jobs)
        if closed_matches:
            closed_names = ", ".join(f"{j.job_code} ({j.title})" for j, _ in closed_matches)
            return RoleMatchResult(
                declared_role=declared_role,
                suggested_job_id=None,
                assigned_job_id=None,
                assignment_status="Needs Confirmation",
                role_match_confidence=0.35,
                evidence=(
                    f"Declared role '{declared_role}' refers to closed/unavailable opening(s): "
                    f"{closed_names}. Select an active opening or keep unassigned."
                ),
                auto_resolved=False,
            )

        # Declared role didn't match any job title/alias -> offer skill suggestion if available
        suggestions = _score_inferred_suitability(extracted_text, extracted_skills, active_jobs)
        if suggestions:
            top_job, top_score, matched, _ = suggestions[0]
            return RoleMatchResult(
                declared_role=declared_role,
                suggested_job_id=top_job.id,
                assigned_job_id=None,
                assignment_status="Needs Confirmation",
                role_match_confidence=round(top_score * 0.7, 2),
                evidence=(
                    f"Declared role '{declared_role}' has no active title/alias match; "
                    f"suggested {top_job.job_code} ({top_job.title}) by skill overlap ({', '.join(matched) or 'keywords'})."
                ),
                auto_resolved=False,
            )

        return RoleMatchResult(
            declared_role=declared_role,
            suggested_job_id=None,
            assigned_job_id=None,
            assignment_status="Unassigned",
            role_match_confidence=0.0,
            evidence=f"Declared role '{declared_role}' did not match any active opening.",
            auto_resolved=False,
        )

    # No explicit application intent declared -> suggest only, never auto-resolve
    suggestions = _score_inferred_suitability(extracted_text, extracted_skills, active_jobs)
    if not suggestions:
        return RoleMatchResult(
            declared_role=None,
            suggested_job_id=None,
            assigned_job_id=None,
            assignment_status="Unassigned",
            role_match_confidence=0.0,
            evidence="No intended role declared and no mandatory skill overlap with active openings.",
            auto_resolved=False,
        )

    top_job, top_score, matched_skills, keyword_hit = suggestions[0]
    runner_up_score = suggestions[1][1] if len(suggestions) > 1 else 0.0

    # Ambiguous / tied inferred suitability across multiple roles
    if len(suggestions) > 1 and (top_score - runner_up_score) < 0.15 and runner_up_score >= 0.4:
        tied_names = ", ".join(
            f"{j.job_code} ({j.title}, {int(s * 100)}%)"
            for j, s, _, _ in suggestions[:3]
            if (top_score - s) < 0.15
        )
        return RoleMatchResult(
            declared_role=None,
            suggested_job_id=top_job.id,
            assigned_job_id=None,
            assignment_status="Needs Confirmation",
            role_match_confidence=top_score,
            evidence=(
                f"No intended role declared; comparable skill overlap across {tied_names}. "
                "Recruiter confirmation required."
            ),
            auto_resolved=False,
        )

    if top_score >= 0.45:
        basis_parts = []
        if matched_skills:
            basis_parts.append(f"skills [{', '.join(matched_skills)}]")
        if keyword_hit:
            basis_parts.append("resume title/domain keywords")
        return RoleMatchResult(
            declared_role=None,
            suggested_job_id=top_job.id,
            assigned_job_id=None,
            assignment_status="Suggested Match",
            role_match_confidence=top_score,
            evidence=(
                f"No intended role declared; suggested {top_job.job_code} ({top_job.title}) "
                f"based on {' and '.join(basis_parts)}."
            ),
            auto_resolved=False,
        )

    return RoleMatchResult(
        declared_role=None,
        suggested_job_id=None,
        assigned_job_id=None,
        assignment_status="Unassigned",
        role_match_confidence=top_score,
        evidence=(
            "No intended role declared and skill overlap with active openings is too weak "
            "for automatic suggestion."
        ),
        auto_resolved=False,
    )
