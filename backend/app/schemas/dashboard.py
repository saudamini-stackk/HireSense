from pydantic import BaseModel


class DepartmentCount(BaseModel):
    department: str
    active: int
    closed: int
    total: int


class DashboardJobSnapshot(BaseModel):
    id: int
    job_code: str
    title: str
    department: str
    location: str
    remote_eligible: bool
    status: str
    current_version: int
    screening_threshold: int
    application_count: int


class ActivityPoint(BaseModel):
    label: str
    received: int
    shortlisted: int


class DistributionPoint(BaseModel):
    name: str
    value: int
    type: str
    color: str


class RecentApplicationItem(BaseModel):
    id: int
    application_code: str
    candidate_code: str
    name: str
    initials: str
    job: str
    job_code: str
    score: int | None
    status: str
    type: str
    date: str
    parsing_confidence: float


class MeasuredParsingStats(BaseModel):
    total_evaluated: int
    cleanly_parsed: int
    low_confidence_or_failed: int
    measured_success_rate_pct: float
    avg_confidence: float
    metric_label: str


class FairnessDashboardStats(BaseModel):
    has_audits: bool
    latest_audit_code: str | None
    latest_job_code: str | None
    latest_outcome: str
    latest_lowest_parity_pct: float | None
    latest_audit_at: str | None
    open_investigations_count: int
    total_audits_count: int


class DashboardSummaryResponse(BaseModel):
    total_jobs: int
    active_jobs: int
    closed_jobs: int
    total_criteria_versions: int
    unique_candidates: int
    total_applications: int
    shortlisted_count: int
    waitlisted_count: int
    rejected_count: int
    manual_review_count: int
    pending_role_assignments: int
    fairness: FairnessDashboardStats
    measured_parsing: MeasuredParsingStats
    activity_series: list[ActivityPoint]
    screening_distribution: list[DistributionPoint]
    recent_applications: list[RecentApplicationItem]
    jobs_by_department: list[DepartmentCount]
    recent_jobs: list[DashboardJobSnapshot]
    baselines: dict[str, str | int]
    targets: dict[str, str | int]
