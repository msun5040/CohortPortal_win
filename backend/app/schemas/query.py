from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class Filter(BaseModel):
    field: str
    op: Literal[
        "in", "not_in", "eq", "ne", "gt", "gte", "lt", "lte",
        "between", "is_null", "not_null", "contains",
    ] = "in"
    value: Any = None


class CohortQuery(BaseModel):
    filters: list[Filter] = Field(default_factory=list)
    logic: Literal["AND", "OR"] = "AND"

    def as_dicts(self) -> list[dict]:
        return [f.model_dump() for f in self.filters]


class SubjectQuery(CohortQuery):
    limit: int = Field(default=50, ge=1, le=1000)
    offset: int = Field(default=0, ge=0)
    sort: str = "subject_id"
    order: Literal["asc", "desc"] = "asc"


class AggregateQuery(CohortQuery):
    group_by: str
    limit: int = Field(default=25, ge=1, le=100)


class HistogramQuery(CohortQuery):
    field_key: str = Field(alias="field")
    bins: int = Field(default=20, ge=4, le=60)

    model_config = {"populate_by_name": True}


class SurvivalQuery(CohortQuery):
    stratify_by: str | None = None
