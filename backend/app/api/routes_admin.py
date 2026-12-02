"""Access administration: approve researchers, read the query log."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_admin
from app.db import models
from app.db.session import get_db
from app.utils import as_utc
from app.schemas.auth import UserOut

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users", response_model=list[UserOut])
def list_users(
    status_filter: str | None = Query(default=None, alias="status"),
    principal: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(models.User).order_by(models.User.created_at.desc())
    if status_filter:
        stmt = stmt.where(models.User.status == status_filter)
    return db.scalars(stmt).all()


@router.post("/users/{user_id}/approve", response_model=UserOut)
def approve_user(
    user_id: int,
    principal: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.get(models.User, user_id)
    if user is None:
        raise HTTPException(404, "No such user.")
    user.status = "approved"
    user.approved_at = datetime.utcnow()
    user.approved_by = principal.user.email
    db.commit()
    db.refresh(user)
    return user


@router.post("/users/{user_id}/suspend", response_model=UserOut)
def suspend_user(
    user_id: int,
    principal: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.get(models.User, user_id)
    if user is None:
        raise HTTPException(404, "No such user.")
    if user.id == principal.user.id:
        raise HTTPException(400, "You cannot suspend your own account.")
    user.status = "suspended"
    db.commit()
    db.refresh(user)
    return user


@router.get("/query-log")
def query_log(
    limit: int = Query(default=200, le=2000),
    principal: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(models.QueryLog).order_by(models.QueryLog.created_at.desc()).limit(limit)
    ).all()
    users = {u.id: u for u in db.scalars(select(models.User)).all()}
    return [
        {
            "id": r.id,
            "user": users[r.user_id].email if r.user_id in users else None,
            "endpoint": r.endpoint,
            "query": r.query_json,
            "result_count": r.result_count,
            "via_api_key": r.api_key_id is not None,
            "created_at": as_utc(r.created_at),
        }
        for r in rows
    ]


@router.post("/reload", status_code=202)
def request_reload(
    principal: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Queue a refresh from REDCap.

    This does not pull anything. The web process holds no REDCap token by
    design, so it records the request and the loader worker -- which does,
    and which may run on another host -- picks it up.
    """
    active = db.scalar(
        select(models.LoadRun).where(models.LoadRun.status.in_(("queued", "running")))
    )
    if active is not None:
        raise HTTPException(
            409,
            f"A load is already {active.status} (requested "
            f"{active.requested_at:%Y-%m-%d %H:%M}). Wait for it to finish.",
        )
    job = models.LoadRun(
        source="live", trigger="manual", requested_by=principal.user.email
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return _run_out(job)


@router.get("/reload")
def reload_history(
    limit: int = Query(default=20, le=200),
    principal: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    runs = db.scalars(
        select(models.LoadRun).order_by(models.LoadRun.requested_at.desc()).limit(limit)
    ).all()
    return {
        "runs": [_run_out(r) for r in runs],
        "data_as_of": as_utc(db.scalar(
            select(func.max(models.LoadRun.finished_at))
            .where(models.LoadRun.status == "success")
        )),
    }


def _run_out(run: models.LoadRun) -> dict:
    return {
        "id": run.id,
        "source": run.source,
        "trigger": run.trigger,
        "status": run.status,
        "requested_by": run.requested_by,
        "requested_at": as_utc(run.requested_at),
        "started_at": as_utc(run.started_at),
        "finished_at": as_utc(run.finished_at),
        "subjects_loaded": run.subjects_loaded,
        "subjects_removed": run.subjects_removed,
        # the loader's own output, so a failure explains itself
        "message": run.message[-2000:] if run.message else "",
    }


@router.get("/audit")
def phi_audit(
    principal: Principal = Depends(require_admin),
):
    """Re-run the identifier scan against the live portal database."""
    from app.etl import verify

    findings = verify.audit()
    return {"clean": not findings, "findings": findings}
