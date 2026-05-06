from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

JobType = Literal["full_time", "part_time", "remote"]
UserRole = Literal["job_seeker", "employer"]


class LocationFilter(str, Enum):
    """Predefined location values accepted by the jobs filter API."""

    Jakarta = "Jakarta"
    Bogor = "Bogor"
    Depok = "Depok"


class UserPublic(BaseModel):
    id: int
    email: str
    role: UserRole


class AuthSuccess(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserPublic


class RegisterBody(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6)
    role: UserRole


class LoginBody(BaseModel):
    email: EmailStr
    password: str


class JobCreate(BaseModel):
    title: str
    description: str
    location: str
    job_type: JobType


class JobUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    location: str | None = None
    job_type: JobType | None = None


class JobOut(BaseModel):
    id: int
    employer_id: int
    title: str
    description: str
    location: str
    job_type: JobType
    created_at: datetime
    employer_email: str | None = None

    model_config = {"from_attributes": True}


class ApplicationOut(BaseModel):
    id: int
    job_id: int
    seeker_id: int
    applicant_name: str
    applicant_email: str
    cv_path: str | None
    created_at: datetime
    job_title: str | None = None

    model_config = {"from_attributes": True}
