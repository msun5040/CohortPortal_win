"""Kaplan-Meier estimation and the log-rank test.

Implemented directly rather than pulled from lifelines: the estimator is
twenty lines, and the dependency would otherwise drag scipy and pandas into
a service whose only other requirement is SQLAlchemy.
"""
from __future__ import annotations

import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import models
from app.services.query_engine import FIELDS, QueryError, build_condition


# --------------------------------------------------------------------------
# chi-square upper tail, so the log-rank test reports a real p-value
# --------------------------------------------------------------------------


def _gamma_q(a: float, x: float) -> float:
    """Regularized upper incomplete gamma Q(a, x), via series or continued
    fraction depending on which converges (Numerical Recipes 6.2)."""
    if x < 0 or a <= 0:
        return float("nan")
    if x == 0:
        return 1.0
    log_gamma = math.lgamma(a)

    if x < a + 1:  # series for P(a, x)
        term = 1.0 / a
        total = term
        n = a
        for _ in range(500):
            n += 1
            term *= x / n
            total += term
            if abs(term) < abs(total) * 1e-14:
                break
        return 1.0 - total * math.exp(-x + a * math.log(x) - log_gamma)

    # continued fraction for Q(a, x)
    tiny = 1e-300
    b = x + 1.0 - a
    c = 1.0 / tiny
    d = 1.0 / b
    h = d
    for i in range(1, 500):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < tiny:
            d = tiny
        c = b + an / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-14:
            break
    return h * math.exp(-x + a * math.log(x) - log_gamma)


def chi2_p(statistic: float, df: int) -> float:
    if df <= 0 or statistic < 0 or math.isnan(statistic):
        return float("nan")
    return _gamma_q(df / 2.0, statistic / 2.0)


# --------------------------------------------------------------------------
# Kaplan-Meier
# --------------------------------------------------------------------------


def km_estimate(observations: list[tuple[int, int]]) -> dict:
    """observations: (time_in_days, event) where event 1 = death, 0 = censored."""
    if not observations:
        return {"points": [], "n": 0, "events": 0, "median": None}

    observations = sorted(observations, key=lambda o: o[0])
    n_total = len(observations)
    times = sorted({t for t, _ in observations})

    survival = 1.0
    variance_sum = 0.0  # Greenwood
    points = [{"time": 0, "survival": 1.0, "at_risk": n_total, "lower": 1.0, "upper": 1.0}]
    median = None

    for t in times:
        at_risk = sum(1 for time, _ in observations if time >= t)
        deaths = sum(1 for time, event in observations if time == t and event == 1)
        if at_risk == 0:
            continue
        if deaths:
            survival *= 1 - deaths / at_risk
            variance_sum += deaths / (at_risk * (at_risk - deaths)) if at_risk > deaths else 0

        stderr = survival * math.sqrt(variance_sum) if variance_sum > 0 else 0.0
        points.append({
            "time": t,
            "survival": round(survival, 5),
            "at_risk": at_risk,
            "events": deaths,
            "lower": round(max(0.0, survival - 1.96 * stderr), 5),
            "upper": round(min(1.0, survival + 1.96 * stderr), 5),
        })
        if median is None and survival <= 0.5:
            median = t

    return {
        "points": points,
        "n": n_total,
        "events": sum(e for _, e in observations),
        "median": median,
        "median_months": round(median / 30.44, 1) if median else None,
    }


def logrank(groups: list[list[tuple[int, int]]]) -> dict:
    """k-sample log-rank test. Returns the statistic, df, and p-value."""
    groups = [g for g in groups if g]
    k = len(groups)
    if k < 2:
        return {"statistic": None, "df": None, "p_value": None}

    all_times = sorted({t for g in groups for t, e in g if e == 1})
    observed = [0.0] * k
    expected = [0.0] * k

    for t in all_times:
        at_risk = [sum(1 for time, _ in g if time >= t) for g in groups]
        total_at_risk = sum(at_risk)
        if total_at_risk == 0:
            continue
        deaths = [sum(1 for time, e in g if time == t and e == 1) for g in groups]
        total_deaths = sum(deaths)
        for i in range(k):
            observed[i] += deaths[i]
            expected[i] += total_deaths * at_risk[i] / total_at_risk

    statistic = sum(
        (observed[i] - expected[i]) ** 2 / expected[i] for i in range(k) if expected[i] > 0
    )
    df = k - 1
    return {
        "statistic": round(statistic, 4),
        "df": df,
        "p_value": chi2_p(statistic, df),
    }


def survival_curves(
    db: Session,
    filters: list[dict],
    logic: str = "AND",
    stratify_by: str | None = None,
    max_strata: int = 6,
) -> dict:
    """Kaplan-Meier for the filtered cohort, optionally split by a field."""
    stmt = select(
        models.Subject.survival_days,
        models.Subject.survival_event,
        models.Subject.id,
    ).where(models.Subject.survival_days.is_not(None), models.Subject.survival_days >= 0)

    condition = build_condition(filters, logic)
    if condition is not None:
        stmt = stmt.where(condition)

    if stratify_by is None:
        rows = db.execute(stmt).all()
        curve = km_estimate([(int(d), int(e)) for d, e, _ in rows])
        return {"stratified_by": None, "curves": [{"label": "All subjects", **curve}]}

    spec = FIELDS.get(stratify_by)
    if spec is None:
        raise QueryError(f"Unknown field {stratify_by!r}")
    if not spec.is_subject:
        raise QueryError(
            f"{stratify_by!r} is recorded per {spec.scope}, so it cannot split "
            "subject-level survival. Stratify by a subject-level field."
        )

    stmt = stmt.add_columns(spec.sa_column).where(spec.sa_column.is_not(None))
    rows = db.execute(stmt).all()

    strata: dict[str, list[tuple[int, int]]] = {}
    for days, event, _subject_id, value in rows:
        strata.setdefault(str(value), []).append((int(days), int(event)))

    ordered = sorted(strata.items(), key=lambda kv: len(kv[1]), reverse=True)[:max_strata]
    curves = [{"label": label, **km_estimate(obs)} for label, obs in ordered]

    return {
        "stratified_by": stratify_by,
        "stratified_label": spec.label,
        "curves": curves,
        "logrank": logrank([obs for _, obs in ordered]),
    }
