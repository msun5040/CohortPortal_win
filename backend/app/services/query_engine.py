"""Filter DSL -> SQLAlchemy.

The registry is built from config/project.yml, not written here. That keeps
the second gate intact -- a query can still only name a declared field -- while
letting a different project expose a different vocabulary without touching
code. A field the mapping does not declare `label`ed is not addressable.

Values live either in a real column or inside the `attrs` JSON blob; the
FieldSpec hides which, so the rest of the engine is unchanged either way.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal

from sqlalchemy import Select, and_, distinct, func, not_, or_, select
from sqlalchemy.orm import Session

from app.db import models
from app.mapping import FieldRule, get_mapping

Scope = str
FieldKind = Literal["categorical", "number", "boolean"]

# Columns that are real columns rather than JSON attributes.
CORE_SUBJECT = {"subject_id", "site", "index_year", "survival_days", "survival_event"}
CORE_EVENT = {"start_day", "end_day", "seq", "kind"}


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    kind: FieldKind
    scope: Scope
    group: str
    column: str | None = None     # a real column
    attr: str | None = None       # a key inside attrs
    unit: str | None = None
    description: str = ""

    @property
    def is_subject(self) -> bool:
        return self.scope == "subject"

    @property
    def model(self):
        return models.Subject if self.is_subject else models.Event

    @property
    def sa_column(self):
        """The SQL expression for this field, column or JSON path alike."""
        model = self.model
        if self.column:
            return getattr(model, self.column)
        expr = model.attrs[self.attr]
        if self.kind == "number":
            return expr.as_float()
        if self.kind == "boolean":
            return expr.as_boolean()
        return expr.as_string()


def _kind_of(rule: FieldRule) -> FieldKind:
    if rule.derive == "bool":
        return "boolean"
    if rule.derive in {"int", "age", "day_offset", "year"}:
        return "number"
    return "categorical"


def _build_fields() -> dict[str, FieldSpec]:
    """Every queryable field: the intrinsic ones, plus whatever is mapped."""
    mapping = get_mapping()
    specs: dict[str, FieldSpec] = {
        "subject_id": FieldSpec("subject_id", "Subject", "categorical", "subject",
                                "Identity", column="subject_id"),
        "site": FieldSpec("site", "Enrolling site", "categorical", "subject",
                          "Identity", column="site"),
        "index_year": FieldSpec("index_year", "Year of diagnosis", "number", "subject",
                                "Identity", column="index_year", unit="year"),
        "survival_days": FieldSpec(
            "survival_days", "Follow-up", "number", "subject", "Outcome",
            column="survival_days", unit="days",
            description="Index date to death or last contact; censored when the "
                        "subject is alive."),
    }

    for rule in mapping.queryable_rules():
        key = rule.key
        if key is None:
            continue
        # A key can collide across scopes -- a specimen's `site` against the
        # subject's enrolling `site`. Qualifying the newcomer keeps both
        # addressable instead of silently dropping one.
        if key in specs:
            if specs[key].scope == rule.scope:
                continue
            key = f"{rule.scope}_{rule.key}"
            if key in specs:
                continue
        core = CORE_SUBJECT if rule.scope == "subject" else CORE_EVENT
        specs[key] = FieldSpec(
            key=key,
            label=rule.label or key.replace("_", " ").capitalize(),
            kind=_kind_of(rule),
            scope=rule.scope,
            group=rule.group or "Other",
            # storage still uses the rule's own key, not the qualified one
            column=rule.key if rule.key in core else None,
            attr=None if rule.key in core else rule.key,
            unit=rule.unit,
        )

    # The transform derives a decade bucket alongside any `age` field. It is
    # generated for every project, so it is queryable without being declared.
    for rule in mapping.rules_for("subject").values():
        if rule.derive == "age" and rule.key:
            specs[f"{rule.key}_group"] = FieldSpec(
                f"{rule.key}_group", f"{rule.label or rule.key} group", "categorical",
                "subject", rule.group or "Demographics", attr=f"{rule.key}_group")

    # Rollups are subject-scoped by construction.
    for key, kind, source_key, agg, label, group in mapping.rollup_specs():
        source = mapping.rules_for(kind).get(source_key)
        specs[key] = FieldSpec(
            key=key, label=label,
            kind="boolean" if agg == "any" else (
                _kind_of(source) if source else "categorical"),
            scope="subject", group=group, attr=key,
        )

    # Per-instrument event counts are generated by the loader for every
    # project, so they are queryable everywhere without being declared.
    for kind in mapping.event_kinds():
        title = mapping.instrument(kind).get("title", kind)
        specs[f"n_{kind}"] = FieldSpec(
            f"n_{kind}", f"Number of {title.lower()}", "number", "subject",
            "Counts", attr=f"n_{kind}")
    return specs


@lru_cache
def _fields() -> dict[str, FieldSpec]:
    return _build_fields()


class _FieldRegistry(dict):
    """Lazy view over the mapping-derived registry."""

    def __getitem__(self, key):
        return _fields()[key]

    def get(self, key, default=None):
        return _fields().get(key, default)

    def __contains__(self, key):
        return key in _fields()

    def values(self):
        return _fields().values()

    def keys(self):
        return _fields().keys()

    def items(self):
        return _fields().items()

    def __iter__(self):
        return iter(_fields())

    def __len__(self):
        return len(_fields())


FIELDS = _FieldRegistry()


OPERATORS = {
    "in", "not_in", "eq", "ne", "gt", "gte", "lt", "lte",
    "between", "is_null", "not_null", "contains",
}


class QueryError(ValueError):
    pass


def _coerce(spec: FieldSpec, value: Any) -> Any:
    if spec.kind == "number":
        try:
            return float(value)
        except (TypeError, ValueError) as exc:
            raise QueryError(f"{spec.key} expects a number, got {value!r}") from exc
    if spec.kind == "boolean":
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"true", "1", "yes"}
    return str(value)


def _predicate(spec: FieldSpec, op: str, value: Any):
    col = spec.sa_column

    if op == "is_null":
        return col.is_(None)
    if op == "not_null":
        return col.is_not(None)

    if op in {"in", "not_in"}:
        if not isinstance(value, list) or not value:
            raise QueryError(f"{spec.key}: '{op}' needs a non-empty list")
        values = [_coerce(spec, v) for v in value]
        clause = col.in_(values)
        return not_(clause) if op == "not_in" else clause

    if op == "between":
        if not isinstance(value, list) or len(value) != 2:
            raise QueryError(f"{spec.key}: 'between' needs [low, high]")
        low, high = (_coerce(spec, v) for v in value)
        return col.between(low, high)

    if op == "contains":
        if spec.kind != "categorical":
            raise QueryError(f"{spec.key}: 'contains' only applies to text fields")
        return col.ilike(f"%{value}%")

    coerced = _coerce(spec, value)

    # Dispatched lazily: building every comparison up front would evaluate
    # `col > True` for a boolean equality test, which SQLAlchemy rejects.
    if op == "eq":
        return col.is_(coerced) if isinstance(coerced, bool) else col == coerced
    if op == "ne":
        return col.is_not(coerced) if isinstance(coerced, bool) else col != coerced
    if op == "gt":
        return col > coerced
    if op == "gte":
        return col >= coerced
    if op == "lt":
        return col < coerced
    if op == "lte":
        return col <= coerced
    raise QueryError(f"{spec.key}: operator {op!r} is not valid here")


def build_condition(filters: list[dict], logic: str = "AND"):
    """Turn the filter list into one SQLAlchemy condition over Subject.

    Filters on a child table become an EXISTS correlated to the subject, so
    "was treated with bevacizumab" selects the patient, not the drug course,
    and two child filters can be satisfied by two different rows -- which is
    the clinically correct reading of "had a recurrence AND got lomustine".
    """
    clauses = []
    for raw in filters:
        key = raw.get("field")
        op = raw.get("op", "in")
        value = raw.get("value")

        spec = FIELDS.get(key)
        if spec is None:
            raise QueryError(f"Unknown field {key!r}")
        if op not in OPERATORS:
            raise QueryError(f"Unknown operator {op!r}")

        predicate = _predicate(spec, op, value)

        if spec.is_subject:
            clauses.append(predicate)
        else:
            # An event-scoped filter selects the subject who has a matching
            # event, constrained to that instrument -- so "surgery type" only
            # ever looks at surgeries.
            clauses.append(
                select(models.Event.id)
                .where(
                    models.Event.subject_pk == models.Subject.id,
                    models.Event.kind == spec.scope,
                    predicate,
                )
                .exists()
            )

    if not clauses:
        return None
    return or_(*clauses) if logic.upper() == "OR" else and_(*clauses)


def subject_query(filters: list[dict], logic: str = "AND") -> Select:
    stmt = select(models.Subject)
    condition = build_condition(filters, logic)
    if condition is not None:
        stmt = stmt.where(condition)
    return stmt


def count_subjects(db: Session, filters: list[dict], logic: str = "AND") -> int:
    stmt = select(func.count(distinct(models.Subject.id)))
    condition = build_condition(filters, logic)
    if condition is not None:
        stmt = stmt.where(condition)
    return db.scalar(stmt) or 0


def reset_registry() -> None:
    """Drop the cached registry after the mapping file changes."""
    _fields.cache_clear()


def field_catalog(db: Session) -> list[dict]:
    """Every queryable field with its observed values, for the filter UI.

    Value lists come from the data rather than a hardcoded vocabulary so a
    new dropdown option in REDCap shows up after the next load without a
    code change.
    """
    catalog = []
    for spec in FIELDS.values():
        entry: dict[str, Any] = {
            "key": spec.key,
            "label": spec.label,
            "kind": spec.kind,
            "group": spec.group,
            "scope": spec.scope,
            "unit": spec.unit,
            "description": spec.description,
        }
        if spec.kind == "categorical":
            stmt = select(spec.sa_column, func.count()).where(spec.sa_column.is_not(None))
            if not spec.is_subject:
                stmt = stmt.where(models.Event.kind == spec.scope)
            rows = db.execute(
                stmt.group_by(spec.sa_column).order_by(func.count().desc()).limit(60)
            ).all()
            entry["values"] = [{"value": v, "count": c} for v, c in rows]
        elif spec.kind == "number":
            stmt = select(func.min(spec.sa_column), func.max(spec.sa_column))
            if not spec.is_subject:
                stmt = stmt.where(models.Event.kind == spec.scope)
            low, high = db.execute(stmt).one()
            entry["min"] = low
            entry["max"] = high
        catalog.append(entry)
    return catalog
