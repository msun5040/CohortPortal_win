from __future__ import annotations

from datetime import datetime

from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, PlainSerializer

from app.utils import as_utc

# Database timestamps are naive UTC. Serialized bare, a browser reads them as
# local time; marking the offset makes the client convert correctly.
UtcDatetime = Annotated[
    datetime, PlainSerializer(lambda v: as_utc(v).isoformat() if v else None,
                              return_type=str | None)
]


class RegisterRequest(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=160)
    institution: str = Field(min_length=1, max_length=160)
    purpose: str = Field(default="", max_length=2000)
    password: str = Field(min_length=12, max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    institution: str
    role: str
    status: str
    created_at: UtcDatetime | None = None


class ApiKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    prefix: str
    created_at: UtcDatetime | None = None
    last_used_at: UtcDatetime | None = None
    revoked_at: UtcDatetime | None = None


class ApiKeyCreated(ApiKeyOut):
    key: str  # shown once, at creation


class CohortIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = ""
    query: dict


class CohortOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    subject_count: int
    created_at: UtcDatetime | None = None
    query: dict | None = None
