"""Group-by counts, with disclosure control.

A researcher can run any number of queries. If every bucket reports its exact
count, a sequence of narrowing queries reconstructs individual records --
the standard differencing attack. Two mitigations apply here:

  * primary suppression: buckets below MIN_CELL_SIZE report no count;
  * complementary suppression: if exactly one bucket is suppressed, the next
    smallest is suppressed too, because otherwise the hidden count is just
    the total minus everything visible.
"""
from __future__ import annotations

from sqlalchemy import and_, distinct, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import models
from app.services.query_engine import FIELDS, QueryError, build_condition


def group_counts(
    db: Session,
    group_by: str,
    filters: list[dict],
    logic: str = "AND",
    limit: int = 25,
) -> dict:
    spec = FIELDS.get(group_by)
    if spec is None:
        raise QueryError(f"Unknown field {group_by!r}")

    stmt = select(spec.sa_column, func.count(distinct(models.Subject.id)))
    stmt = stmt.select_from(models.Subject)
    if not spec.is_subject:
        stmt = stmt.join(
            models.Event,
            and_(models.Event.subject_pk == models.Subject.id,
                 models.Event.kind == spec.scope),
        )

    condition = build_condition(filters, logic)
    if condition is not None:
        stmt = stmt.where(condition)

    rows = db.execute(
        stmt.where(spec.sa_column.is_not(None))
        .group_by(spec.sa_column)
        .order_by(func.count(distinct(models.Subject.id)).desc())
    ).all()

    buckets = [{"value": _label(v), "count": int(c), "suppressed": False} for v, c in rows]
    buckets, suppressed_total = _suppress(buckets)

    head, tail = buckets[:limit], buckets[limit:]
    if tail:
        visible = sum(b["count"] for b in tail if not b["suppressed"])
        head.append({
            "value": "Other",
            "count": visible,
            "suppressed": False,
            "rollup_of": len(tail),
        })

    return {
        "field": group_by,
        "label": spec.label,
        "kind": spec.kind,
        "buckets": head,
        "suppressed_buckets": suppressed_total,
        "min_cell_size": settings.min_cell_size if settings.suppression_enabled else None,
    }


def _label(value) -> str:
    if value is True:
        return "Yes"
    if value is False:
        return "No"
    return str(value)


def _suppress(buckets: list[dict]) -> tuple[list[dict], int]:
    if not settings.suppression_enabled:
        return buckets, 0

    threshold = settings.min_cell_size
    small = [b for b in buckets if b["count"] < threshold]

    # Complementary suppression: hiding exactly one bucket hides nothing,
    # since it is recoverable from the total. Hide the next smallest as well.
    if len(small) == 1:
        remaining = sorted(
            (b for b in buckets if b not in small), key=lambda b: b["count"]
        )
        if remaining:
            small.append(remaining[0])

    for bucket in small:
        bucket["suppressed"] = True
        bucket["count"] = None

    return buckets, len(small)


def histogram(
    db: Session,
    field: str,
    filters: list[dict],
    logic: str = "AND",
    bins: int = 20,
) -> dict:
    spec = FIELDS.get(field)
    if spec is None or spec.kind != "number":
        raise QueryError(f"{field!r} is not a numeric field")

    stmt = select(spec.sa_column).select_from(models.Subject)
    if not spec.is_subject:
        stmt = stmt.join(
            models.Event,
            and_(models.Event.subject_pk == models.Subject.id,
                 models.Event.kind == spec.scope),
        )
    stmt = stmt.where(spec.sa_column.is_not(None))

    condition = build_condition(filters, logic)
    if condition is not None:
        stmt = stmt.where(condition)

    values = sorted(float(v) for (v,) in db.execute(stmt).all())
    if not values:
        return {"field": field, "label": spec.label, "bins": [], "n": 0}

    low, high = values[0], values[-1]
    if high == low:
        high = low + 1
    width = (high - low) / bins

    counts = [0] * bins
    for value in values:
        index = min(int((value - low) / width), bins - 1)
        counts[index] += 1

    return {
        "field": field,
        "label": spec.label,
        "unit": spec.unit,
        "n": len(values),
        "median": values[len(values) // 2],
        "mean": sum(values) / len(values),
        "min": low,
        "max": values[-1],
        "bins": [
            {"start": low + i * width, "end": low + (i + 1) * width, "count": c}
            for i, c in enumerate(counts)
        ],
    }
