from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal, current_principal
from app.db import models
from app.db.session import get_db
from app.schemas.auth import CohortIn, CohortOut
from app.services.query_engine import QueryError, count_subjects

router = APIRouter(prefix="/cohorts", tags=["cohorts"])


def _to_out(cohort: models.Cohort, include_query: bool = False) -> CohortOut:
    return CohortOut(
        id=cohort.id,
        name=cohort.name,
        description=cohort.description,
        subject_count=cohort.subject_count,
        created_at=cohort.created_at,
        query=json.loads(cohort.query_json) if include_query else None,
    )


@router.get("", response_model=list[CohortOut])
def list_cohorts(
    principal: Principal = Depends(current_principal), db: Session = Depends(get_db)
):
    cohorts = db.scalars(
        select(models.Cohort)
        .where(models.Cohort.user_id == principal.user.id)
        .order_by(models.Cohort.updated_at.desc())
    ).all()
    return [_to_out(c) for c in cohorts]


@router.post("", response_model=CohortOut, status_code=201)
def save_cohort(
    payload: CohortIn,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    filters = payload.query.get("filters", [])
    logic = payload.query.get("logic", "AND")
    try:
        count = count_subjects(db, filters, logic)
    except QueryError as exc:
        raise HTTPException(400, str(exc)) from exc

    cohort = models.Cohort(
        user_id=principal.user.id,
        name=payload.name,
        description=payload.description,
        query_json=json.dumps(payload.query),
        subject_count=count,
    )
    db.add(cohort)
    db.commit()
    db.refresh(cohort)
    return _to_out(cohort, include_query=True)


@router.get("/{cohort_id}", response_model=CohortOut)
def get_cohort(
    cohort_id: int,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    cohort = db.get(models.Cohort, cohort_id)
    if cohort is None or cohort.user_id != principal.user.id:
        raise HTTPException(404, "No such cohort.")
    return _to_out(cohort, include_query=True)


@router.delete("/{cohort_id}", status_code=204)
def delete_cohort(
    cohort_id: int,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    cohort = db.get(models.Cohort, cohort_id)
    if cohort is None or cohort.user_id != principal.user.id:
        raise HTTPException(404, "No such cohort.")
    db.delete(cohort)
    db.commit()
