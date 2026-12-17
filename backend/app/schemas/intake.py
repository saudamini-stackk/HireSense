from pydantic import BaseModel, Field


class IntakeAssignRequest(BaseModel):
    job_id: int | None = None


class IntakeConfirmRequest(BaseModel):
    job_id: int = Field(..., ge=1)


class BulkConfirmItem(BaseModel):
    intake_id: int = Field(..., ge=1)
    job_id: int = Field(..., ge=1)


class IntakeBulkConfirmRequest(BaseModel):
    items: list[BulkConfirmItem] = Field(..., min_length=1)
