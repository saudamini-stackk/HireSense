from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field, field_validator


class RunAuditRequest(BaseModel):
    job_id: int = Field(..., ge=1)
    dimension: str = Field(default="university_tier", min_length=1, max_length=64)
    criteria_version: int | None = Field(default=None, ge=1)
    date_from: datetime | None = None
    date_to: datetime | None = None
    notes: str = Field(default="", max_length=500)


class InvestigationUpdateRequest(BaseModel):
    status: Literal["Open", "Under Investigation", "Resolved"]
    assigned_reviewer: str = Field(default="Lead Recruiter", min_length=2, max_length=120)
    suspected_cause: str | None = Field(default=None, max_length=64)
    investigation_notes: str = Field(default="", max_length=2000)
    corrective_action: str = Field(default="", max_length=2000)
    follow_up_audit_id: int | None = Field(default=None, ge=1)


class AuditDimensionCreate(BaseModel):
    key: str = Field(..., min_length=2, max_length=64)
    label: str = Field(..., min_length=2, max_length=120)
    allowed_groups: list[str] = Field(..., min_length=2)
    description: str = Field(default="", max_length=400)

    @field_validator("key")
    @classmethod
    def normalize_key(cls, v: str) -> str:
        cleaned = v.strip().lower().replace(" ", "_")
        if not cleaned:
            raise ValueError("Dimension key cannot be blank.")
        return cleaned

    @field_validator("allowed_groups")
    @classmethod
    def clean_groups(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in values:
            item = raw.strip()
            if item and item.lower() not in seen:
                seen.add(item.lower())
                cleaned.append(item)
        if len(cleaned) < 2:
            raise ValueError("Provide at least two distinct group labels.")
        return cleaned


class CandidateAuditAttributesUpdate(BaseModel):
    attributes: dict[str, str | None]


class ScheduleUpdateRequest(BaseModel):
    enabled: bool
    frequency: Literal["daily", "weekly", "monthly"]
    dimension: str = Field(default="university_tier", min_length=1, max_length=64)
