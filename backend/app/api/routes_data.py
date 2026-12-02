"""The research API: metadata, cohort counts, subjects, aggregates, survival."""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import Principal, current_principal, log_query
from app.config import settings
from app.db import models
from app.db.session import get_db
from app.schemas.query import (
    AggregateQuery,
    CohortQuery,
    HistogramQuery,
    SubjectQuery,
    SurvivalQuery,
)
from app.mapping import get_mapping
from app.utils import as_utc
from app.schemas.subject import SubjectDetail, SubjectOut, SubjectPage
from app.services import aggregate, survival
from app.services.query_engine import (
    FIELDS,
    QueryError,
    count_subjects,
    field_catalog,
    subject_query,
)

router = APIRouter(tags=["data"])


def _guard(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except QueryError as exc:
        raise HTTPException(400, str(exc)) from exc


# --------------------------------------------------------------------------
# Metadata
# --------------------------------------------------------------------------


@router.get("/meta/fields", summary="Every queryable field and its values")
def get_fields(
    principal: Principal = Depends(current_principal), db: Session = Depends(get_db)
):
    return {
        "fields": field_catalog(db),
        "operators": sorted(
            ["in", "not_in", "eq", "ne", "gt", "gte", "lt", "lte",
             "between", "is_null", "not_null", "contains"]
        ),
        "disclosure_control": {
            "min_cell_size": settings.min_cell_size,
            "enabled": settings.suppression_enabled,
        },
    }


@router.get("/meta/summary", summary="Top-level counts for the whole bank")
def get_summary(
    principal: Principal = Depends(current_principal), db: Session = Depends(get_db)
):
    mapping = get_mapping()
    counts = {
        kind: db.scalar(
            select(func.count(models.Event.id)).where(models.Event.kind == kind)
        ) or 0
        for kind in mapping.event_kinds()
    }
    # Freshness is when we last successfully synced, not when a row last
    # changed. Those differ whenever a refresh finds nothing new -- and a
    # researcher told "as of yesterday" after a clean sync today would draw
    # the wrong conclusion about how current the portal is.
    as_of = db.scalar(
        select(func.max(models.LoadRun.finished_at))
        .where(models.LoadRun.status == "success")
    ) or db.scalar(select(func.max(models.Subject.updated_at)))
    return {
        "project": mapping.name,
        "data_as_of": as_utc(as_of).isoformat() if as_of else None,
        "subjects": db.scalar(select(func.count(models.Subject.id))) or 0,
        "events": counts,
        "index_year_range": list(
            db.execute(
                select(func.min(models.Subject.index_year),
                       func.max(models.Subject.index_year))
            ).one()
        ),
    }


@router.get("/meta/views", summary="Which fields the client should show where")
def get_views(principal: Principal = Depends(current_principal)):
    """Chart and table selections come from the mapping, not the client.

    The frontend holds no field names as a result -- pointing the portal at a
    different project changes what it renders with no rebuild.
    """
    mapping = get_mapping()
    return {
        "project": mapping.name,
        "short_name": mapping.short_name,
        "views": mapping.views,
        "instruments": {
            kind: {
                "title": mapping.instrument(kind).get("title", kind),
                "render": mapping.instrument(kind).get("render", "span"),
                "color": mapping.instrument(kind).get("color", "series"),
                "color_by": mapping.instrument(kind).get("color_by"),
            }
            for kind in mapping.event_kinds()
        },
    }


# --------------------------------------------------------------------------
# Cohort
# --------------------------------------------------------------------------


@router.post("/cohort/count", summary="How many subjects match this query")
def cohort_count(
    payload: CohortQuery,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    total = db.scalar(select(func.count(models.Subject.id))) or 0
    matched = _guard(count_subjects, db, payload.as_dicts(), payload.logic)
    return {"count": matched, "total": total}


@router.post("/subjects/query", response_model=SubjectPage, summary="Matching subjects")
def query_subjects(
    payload: SubjectQuery,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    filters = payload.as_dicts()
    total = _guard(count_subjects, db, filters, payload.logic)

    spec = FIELDS.get(payload.sort)
    sort_column = (
        spec.sa_column
        if spec and spec.scope == "subject"
        else models.Subject.subject_id
    )
    stmt = _guard(subject_query, filters, payload.logic).order_by(
        sort_column.desc() if payload.order == "desc" else sort_column.asc()
    )

    subjects = db.scalars(stmt.limit(payload.limit).offset(payload.offset)).all()
    log_query(db, principal, "subjects/query", payload.model_dump(), total)

    return SubjectPage(
        total=total,
        limit=payload.limit,
        offset=payload.offset,
        subjects=[SubjectOut.model_validate(s) for s in subjects],
    )


@router.get("/subjects/{subject_id}", response_model=SubjectDetail, summary="One subject")
def get_subject(
    subject_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    subject = db.scalar(
        select(models.Subject)
        .where(models.Subject.subject_id == subject_id)
        .options(selectinload(models.Subject.events))
    )
    if subject is None:
        raise HTTPException(404, f"No subject {subject_id}.")
    log_query(db, principal, "subjects/detail", {"subject_id": subject_id}, 1)
    return SubjectDetail.model_validate(subject)


@router.post("/subjects/timeline", summary="Day-zero aligned course for many subjects")
def subject_timelines(
    payload: SubjectQuery,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    """Everything needed to draw the swimlane, in one round trip.

    Events are grouped by instrument kind rather than named, so a project
    with different instruments renders without a client change.
    """
    stmt = _guard(subject_query, payload.as_dicts(), payload.logic).options(
        selectinload(models.Subject.events)
    )
    stmt = stmt.order_by(models.Subject.survival_days.desc().nulls_last())
    subjects = db.scalars(stmt.limit(payload.limit).offset(payload.offset)).all()

    lanes = []
    for s in subjects:
        by_kind: dict[str, list[dict]] = {}
        for event in s.events:
            if event.start_day is None:
                continue
            by_kind.setdefault(event.kind, []).append({
                "start": event.start_day,
                "end": event.end_day,
                "attrs": event.attrs,
            })
        lanes.append({
            "subject_id": s.subject_id,
            "site": s.site,
            "survival_days": s.survival_days,
            "survival_event": s.survival_event,
            "attrs": s.attrs,
            "events": by_kind,
        })
    return {"lanes": lanes, "count": len(lanes)}


# --------------------------------------------------------------------------
# Analysis
# --------------------------------------------------------------------------


@router.post("/aggregate", summary="Subject counts grouped by a field")
def post_aggregate(
    payload: AggregateQuery,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    return _guard(
        aggregate.group_counts,
        db, payload.group_by, payload.as_dicts(), payload.logic, payload.limit,
    )


@router.post("/histogram", summary="Distribution of a numeric field")
def post_histogram(
    payload: HistogramQuery,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    return _guard(
        aggregate.histogram,
        db, payload.field_key, payload.as_dicts(), payload.logic, payload.bins,
    )


@router.post("/survival", summary="Kaplan-Meier estimate, optionally stratified")
def post_survival(
    payload: SurvivalQuery,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    result = _guard(
        survival.survival_curves,
        db, payload.as_dicts(), payload.logic, payload.stratify_by,
    )
    log_query(db, principal, "survival", payload.model_dump(), len(result["curves"]))
    return result


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------

def _export_columns() -> list[str]:
    """Subject-level fields, in the mapping's own order."""
    return [k for k, spec in FIELDS.items() if spec.is_subject]


@router.post("/export/csv", summary="Download the cohort as CSV")
def export_csv(
    payload: CohortQuery,
    limit: int = Query(default=10000, le=50000),
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    stmt = _guard(subject_query, payload.as_dicts(), payload.logic).order_by(
        models.Subject.subject_id
    )
    subjects = db.scalars(stmt.limit(limit)).all()
    log_query(db, principal, "export/csv", payload.model_dump(), len(subjects))

    columns = _export_columns()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    for s in subjects:
        writer.writerow([
            getattr(s, c) if hasattr(s, c) else s.attrs.get(c) for c in columns
        ])
    buffer.seek(0)

    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="cohort.csv"'},
    )
