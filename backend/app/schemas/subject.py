"""Response models.

Every field the API can emit is named here, and nothing else can be returned
even if the ORM object carries it. `subject_id` is the REDCap record number,
published by decision -- see the `publish:` flag in config/project.yml.
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: str
    kind: str
    seq: int
    start_day: int | None = None
    end_day: int | None = None
    attrs: dict = {}


class SubjectOut(BaseModel):
    """The generic shape. Project-specific values ride in `attrs`."""

    model_config = ConfigDict(from_attributes=True)

    subject_id: str
    site: str | None = None
    index_year: int | None = None
    survival_days: int | None = None
    survival_event: int = 0
    attrs: dict = {}


class SubjectDetail(SubjectOut):
    events: list[EventOut] = []


class SubjectPage(BaseModel):
    total: int
    limit: int
    offset: int
    subjects: list[SubjectOut]
