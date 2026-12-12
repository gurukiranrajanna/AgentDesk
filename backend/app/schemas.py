"""Pydantic v2 request and response models."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class In(BaseModel):
    """Base for request bodies: unknown fields are refused and strings are trimmed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Credentials(In):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class OwnerSetup(In):
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)


class Me(Out):
    id: int
    email: str


class AuthStatus(BaseModel):
    setup_needed: bool
    signed_in: bool


class ProjectCreate(In):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)


class ProjectUpdate(In):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)


class ProjectOut(Out):
    id: int
    name: str
    description: str
    llm_key_id: int | None
    created_at: datetime
