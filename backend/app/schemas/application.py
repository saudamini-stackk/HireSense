from pydantic import BaseModel, Field, field_validator


class ManualRescreenRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=160)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=40)
    location: str | None = Field(default=None, max_length=120)
    skills: list[str]
    experience_years: float = Field(..., ge=0.0, le=50.0)
    reviewer_notes: str = Field(default="", max_length=2000)

    @field_validator("full_name")
    @classmethod
    def check_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Candidate full name must be at least 2 characters.")
        return cleaned

    @field_validator("skills")
    @classmethod
    def check_skills(cls, value: list[str]) -> list[str]:
        cleaned = [s.strip() for s in value if s and s.strip()]
        if not cleaned:
            raise ValueError("Provide at least one skill before rescreening.")
        return cleaned
