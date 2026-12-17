from datetime import datetime
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=255)
    remember_me: bool = False


class UserResponse(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    initials: str
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    remember_me: bool
    user: UserResponse
