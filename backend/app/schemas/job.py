from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field, field_serializer, field_validator, model_validator

from app.core.datetime_utils import to_utc_iso


class ExperienceBand(BaseModel):
    label: str = Field(..., min_length=1, max_length=60)
    min_years: float = Field(..., ge=0, le=50)
    max_years: float | None = Field(default=None, ge=0, le=60)
    score: int = Field(..., ge=0, le=100)

    @field_validator("label")
    @classmethod
    def clean_label(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Experience band label cannot be empty.")
        return stripped

    @model_validator(mode="after")
    def validate_range(self) -> "ExperienceBand":
        if self.max_years is not None and self.max_years <= self.min_years:
            raise ValueError(
                f"Band '{self.label}': max years must be greater than min years."
            )
        return self


def validate_skills_list(skills: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in skills:
        skill = raw.strip()
        if not skill:
            raise ValueError("Mandatory skills cannot contain empty entries.")
        key = skill.lower()
        if key in seen:
            raise ValueError(f"Duplicate mandatory skill: '{skill}'.")
        seen.add(key)
        cleaned.append(skill)
    if not cleaned:
        raise ValueError("At least one mandatory skill is required.")
    return cleaned


def validate_bands_list(bands: list[ExperienceBand]) -> list[ExperienceBand]:
    if not bands:
        raise ValueError("At least one experience band is required.")

    ordered = sorted(bands, key=lambda b: b.min_years)
    if ordered[0].min_years != 0:
        raise ValueError(
            "Experience bands must start at 0 years to avoid uncalibrated gaps."
        )
    if ordered[-1].max_years is not None:
        raise ValueError(
            f"Highest band '{ordered[-1].label}' must be open-ended (no max years) for {ordered[-1].min_years}+ years."
        )

    for idx, band in enumerate(ordered):
        if band.max_years is None and idx < len(ordered) - 1:
            raise ValueError(
                f"Open-ended band '{band.label}' must be the highest experience range."
            )
        if idx > 0:
            prev = ordered[idx - 1]
            if prev.max_years is not None and band.min_years < prev.max_years:
                raise ValueError(
                    f"Experience bands '{prev.label}' and '{band.label}' must not overlap."
                )
            if prev.max_years is not None and band.min_years > prev.max_years:
                raise ValueError(
                    f"Gap detected between experience bands '{prev.label}' (ends at {prev.max_years}) and '{band.label}' (starts at {band.min_years})."
                )
    return ordered


class CriteriaCreate(BaseModel):
    mandatory_skills: list[str]
    experience_bands: list[ExperienceBand]
    screening_threshold: int = Field(..., ge=0, le=100)
    job_location: str | None = Field(default=None, min_length=2, max_length=120)
    remote_eligible: bool | None = None
    change_note: str | None = Field(default=None, max_length=255)

    @field_validator("job_location")
    @classmethod
    def clean_job_location(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Location cannot be blank.")
        return stripped

    @field_validator("mandatory_skills")
    @classmethod
    def check_skills(cls, value: list[str]) -> list[str]:
        return validate_skills_list(value)

    @field_validator("experience_bands")
    @classmethod
    def check_bands(cls, value: list[ExperienceBand]) -> list[ExperienceBand]:
        return validate_bands_list(value)

    @field_validator("change_note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class JobCreate(CriteriaCreate):
    title: str = Field(..., min_length=2, max_length=160)
    department: str = Field(..., min_length=2, max_length=100)
    description: str = Field(..., min_length=10, max_length=4000)
    location: str = Field(..., min_length=2, max_length=120)
    remote_eligible: bool = False

    @field_validator("title", "department", "description", "location")
    @classmethod
    def strip_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field cannot be blank.")
        return stripped


class JobUpdate(BaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    department: str = Field(..., min_length=2, max_length=100)
    description: str = Field(..., min_length=10, max_length=4000)
    location: str = Field(..., min_length=2, max_length=120)
    remote_eligible: bool = False
    mandatory_skills: list[str] | None = None
    experience_bands: list[ExperienceBand] | None = None
    screening_threshold: int | None = Field(default=None, ge=0, le=100)
    change_note: str | None = Field(default=None, max_length=255)

    @field_validator("title", "department", "description", "location")
    @classmethod
    def strip_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field cannot be blank.")
        return stripped

    @field_validator("mandatory_skills")
    @classmethod
    def check_optional_skills(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return validate_skills_list(value)

    @field_validator("experience_bands")
    @classmethod
    def check_optional_bands(
        cls, value: list[ExperienceBand] | None
    ) -> list[ExperienceBand] | None:
        if value is None:
            return None
        return validate_bands_list(value)


class JobStatusUpdate(BaseModel):
    status: Literal["active", "closed"]


class JobCriteriaVersionResponse(BaseModel):
    id: int
    job_id: int
    version_number: int
    mandatory_skills: list[str]
    experience_bands: list[ExperienceBand]
    screening_threshold: int
    job_location: str | None = None
    remote_eligible: bool | None = None
    change_note: str | None
    created_by: str
    created_at: datetime

    model_config = {"from_attributes": True}

    @field_serializer("created_at")
    def serialize_created_at(self, val: datetime) -> str | None:
        return to_utc_iso(val)


class JobResponse(BaseModel):
    id: int
    job_code: str
    title: str
    department: str
    description: str
    location: str
    remote_eligible: bool
    status: str
    current_version: int
    application_count: int
    created_at: datetime
    updated_at: datetime
    active_criteria: JobCriteriaVersionResponse | None = None
    criteria_versions: list[JobCriteriaVersionResponse] = []

    model_config = {"from_attributes": True}

    @field_serializer("created_at", "updated_at")
    def serialize_timestamps(self, val: datetime) -> str | None:
        return to_utc_iso(val)


class JobSummaryStats(BaseModel):
    total: int
    active: int
    closed: int
    total_criteria_versions: int
    departments: list[str]
    locations: list[str]


class JobListResponse(BaseModel):
    jobs: list[JobResponse]
    summary: JobSummaryStats
