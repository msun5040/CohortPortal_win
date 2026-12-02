"""REDCap rows in, de-identified records out.

The transform is generic and pure. Every field name, every date that means
day zero, every controlled value comes from config/project.yml by way of
app.mapping. Nothing here knows what this particular study records.

Purity matters for the same reason as before: the whole contract can be
tested against synthetic input with no database and no network.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime

from app.config import settings
from app.mapping import FieldRule, ProjectMapping, get_mapping

# Columns that exist on the tables themselves. Everything else a project maps
# lands in the JSON `attrs` blob, so adding a variable needs no migration.
CORE_SUBJECT = {"subject_id", "site", "index_year", "survival_days", "survival_event"}
CORE_EVENT = {"start_day", "end_day"}


@dataclass
class EventRec:
    kind: str
    seq: int
    start_day: int | None = None
    end_day: int | None = None
    attrs: dict = field(default_factory=dict)


@dataclass
class SubjectRec:
    subject_id: str
    site: str | None = None
    index_year: int | None = None
    survival_days: int | None = None
    survival_event: int = 0
    attrs: dict = field(default_factory=dict)
    events: list[EventRec] = field(default_factory=list)


# --------------------------------------------------------------------------
# Primitives
# --------------------------------------------------------------------------

_MISSING = {"", "na", "n/a", "unknown", "not recorded", "none", "null", "--"}
_TRUE = {"yes", "y", "true", "1", "checked", "available", "complete", "done"}


def clean(value) -> str | None:
    """Normalize a REDCap cell to a value or None. Never returns a blank."""
    if value is None:
        return None
    text = str(value).strip()
    return None if text.lower() in _MISSING else text


def parse_date(value) -> date | None:
    text = clean(value)
    if not text:
        return None
    for pattern in ("%Y-%m-%d", "%m/%d/%Y", "%Y/%m/%d", "%d-%b-%Y", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(text[:19], pattern).date()
        except ValueError:
            continue
    return None


def to_int(value) -> int | None:
    text = clean(value)
    if not text:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", text.replace(",", ""))
    return int(float(match.group())) if match else None


def yes(value) -> bool:
    text = clean(value)
    return bool(text) and text.lower() in _TRUE


def days_between(start: date | None, end: date | None) -> int | None:
    if not start or not end:
        return None
    return (end - start).days


def age_bucket(age: int | None) -> str | None:
    if age is None:
        return None
    if age > settings.age_cap:
        return "90+"
    for low in range(0, 90, 10):
        if age < low + 10:
            return f"{low}-{low + 9}"
    return "90+"


# --------------------------------------------------------------------------
# Applying one rule
# --------------------------------------------------------------------------


def _derive(rule: FieldRule, raw, index_date: date | None):
    """Convert a source value per the rule's `derive`, or pass it through."""
    if rule.derive is None:
        return clean(raw)
    if rule.derive == "day_offset":
        return days_between(index_date, parse_date(raw))
    if rule.derive == "int":
        return to_int(raw)
    if rule.derive == "bool":
        return yes(raw)
    if rule.derive == "year":
        d = parse_date(raw)
        return d.year if d else None
    if rule.derive == "age":
        age = to_int(raw)
        # Safe Harbor: everyone above the cap is reported as one bucket.
        return None if age is None else min(age, settings.age_cap + 1)
    if rule.derive == "age_fallback":
        return parse_date(raw)  # resolved later, only if the age is missing
    return clean(raw)


def _store(target: dict, key: str, value, rule: FieldRule) -> None:
    """Write a derived value, merging when several sources feed one key.

    Booleans OR together, because a project routinely records the same fact
    twice (this one has both `wsi` and `digital_inclusion` meaning "there is
    an image"). Anything else takes the first non-null.
    """
    if value is None:
        return
    if rule.derive == "bool":
        target[key] = bool(target.get(key)) or bool(value)
    elif target.get(key) in (None, ""):
        target[key] = value


def _apply_rules(row: dict, rules: dict[str, FieldRule], index_date: date | None) -> dict:
    out: dict = {}
    for source, rule in rules.items():
        if not rule.stored or rule.derive == "age_fallback":
            continue
        if source not in row:
            continue
        _store(out, rule.key, _derive(rule, row.get(source), index_date), rule)
    return out


# --------------------------------------------------------------------------
# The transform
# --------------------------------------------------------------------------


def _index_date(demo: dict, mapping: ProjectMapping) -> date | None:
    for source in [mapping.index_date_from, *mapping.index_date_fallback]:
        found = parse_date(demo.get(source))
        if found:
            return found
    return None


def _resolve_age(subject_attrs: dict, demo: dict, mapping: ProjectMapping,
                 index_date: date | None) -> None:
    """Fill the age from DOB only when the project's age field is blank."""
    age_rule = next(
        (r for r in mapping.rules_for("subject").values() if r.derive == "age"), None
    )
    fallback = next(
        (r for r in mapping.rules_for("subject").values() if r.derive == "age_fallback"),
        None,
    )
    if age_rule is None:
        return
    if subject_attrs.get(age_rule.key) is None and fallback and index_date:
        dob = parse_date(demo.get(fallback.source))
        if dob:
            age = (index_date - dob).days // 365
            subject_attrs[age_rule.key] = min(age, settings.age_cap + 1)
    age = subject_attrs.get(age_rule.key)
    if age is not None:
        subject_attrs.setdefault(f"{age_rule.key}_group", age_bucket(age))


def _outcome(subject: SubjectRec, mapping: ProjectMapping) -> None:
    """Build the survival endpoint from mapped values, per the outcome block."""
    cfg = mapping.outcome
    if not cfg:
        return
    for key in cfg.get("duration_from", []):
        value = subject.attrs.get(key)
        if value is not None:
            subject.survival_days = int(value)
            break
    event_key = cfg.get("event_from")
    if event_key:
        observed = str(subject.attrs.get(event_key) or "").strip().lower()
        wanted = {str(v).strip().lower() for v in cfg.get("event_values", [])}
        subject.survival_event = 1 if observed in wanted else 0


def _rollups(subject: SubjectRec, mapping: ProjectMapping) -> None:
    """Reduce an event field onto the subject, per the `rollups` block."""
    for key, kind, source_key, agg, _label, _group in mapping.rollup_specs():
        values = [
            e.attrs.get(source_key) for e in subject.events
            if e.kind == kind and e.attrs.get(source_key) is not None
        ]
        if not values:
            subject.attrs.setdefault(key, None)
            continue
        if agg == "any":
            subject.attrs[key] = any(bool(v) for v in values)
        elif agg == "last":
            subject.attrs[key] = values[-1]
        elif agg == "min":
            subject.attrs[key] = min(values)
        elif agg == "max":
            subject.attrs[key] = max(values)
        else:  # first -- events are already in chronological order
            subject.attrs[key] = values[0]


def transform_record(rows: list[dict], mapping: ProjectMapping | None = None) -> SubjectRec | None:
    """All REDCap rows for one record -> one de-identified subject."""
    mapping = mapping or get_mapping()

    demo_rows = [r for r in rows if not clean(r.get("redcap_repeat_instrument"))]
    if not demo_rows:
        return None
    demo = demo_rows[0]

    record_num = clean(demo.get(mapping.subject_id.source))
    if not record_num:
        return None

    subject_id, site = mapping.subject_id.apply(record_num)
    index_date = _index_date(demo, mapping)

    subject = SubjectRec(
        subject_id=subject_id,
        site=site,
        index_year=index_date.year if index_date else None,
    )
    subject.attrs = _apply_rules(demo, mapping.rules_for("subject"), index_date)
    if mapping.subject_id.site_field and site:
        subject.attrs.setdefault(mapping.subject_id.site_field, site)
    _resolve_age(subject.attrs, demo, mapping, index_date)

    # ---- repeating instruments ----
    counters: dict[str, int] = {}
    for row in rows:
        instrument = clean(row.get("redcap_repeat_instrument"))
        if not instrument:
            continue
        kind = mapping.kind_for_label(instrument)
        if kind is None:
            continue  # an instrument this project has not mapped

        counters[kind] = counters.get(kind, 0) + 1
        attrs = _apply_rules(row, mapping.rules_for(kind), index_date)
        subject.events.append(
            EventRec(
                kind=kind,
                seq=counters[kind],
                start_day=attrs.pop("start_day", None),
                end_day=attrs.pop("end_day", None),
                attrs=attrs,
            )
        )

    # Chronological order, then renumber, so seq 1 really is the first event.
    subject.events.sort(
        key=lambda e: (e.kind, e.start_day is None, e.start_day or 0)
    )
    per_kind: dict[str, int] = {}
    for event in subject.events:
        per_kind[event.kind] = per_kind.get(event.kind, 0) + 1
        event.seq = per_kind[event.kind]

    # Counts are generic, so they need no configuration.
    for kind in mapping.event_kinds():
        subject.attrs[f"n_{kind}"] = per_kind.get(kind, 0)

    _rollups(subject, mapping)
    _outcome(subject, mapping)
    return subject


def transform_export(rows: list[dict], mapping: ProjectMapping | None = None) -> list[SubjectRec]:
    """Group a flat export by record and transform each one."""
    mapping = mapping or get_mapping()
    id_source = mapping.subject_id.source

    grouped: dict[str, list[dict]] = {}
    for row in rows:
        key = clean(row.get(id_source))
        if key:
            grouped.setdefault(key, []).append(row)

    out: list[SubjectRec] = []
    seen: dict[str, str] = {}
    excluded: list[str] = []
    for record_num, record_rows in grouped.items():
        if mapping.subject_id.is_excluded(record_num):
            excluded.append(record_num)
            continue
        subject = transform_record(record_rows, mapping)
        if subject is None:
            continue
        clash = seen.get(subject.subject_id)
        if clash is not None and mapping.subject_id.on_collision == "fail":
            raise ValueError(
                f"record numbers {clash!r} and {record_num!r} both map to "
                f"{subject.subject_id!r}. Two patients would be merged. Registration "
                f"numbers are supposed to be unique across sites -- check the source, "
                f"or include the site in subject_id.format."
            )
        seen[subject.subject_id] = record_num
        out.append(subject)

    if excluded:
        # Named, not silent: an exclusion list that quietly grows is data loss.
        print(f"[deident] excluded {len(excluded)} non-patient records: "
              f"{', '.join(sorted(excluded)[:5])}"
              f"{' ...' if len(excluded) > 5 else ''}")
    return out


def strip_blocked(rows: list[dict], blocked: set[str]) -> list[dict]:
    """Remove blocked keys from every row before any mapping happens.

    `blocked` comes from REDCap's own identifier flag. Applying it ahead of
    the mapping means a field the project declares to be an identifier cannot
    reach the transform even if the mapping is wrong about it.
    """
    if not blocked:
        return rows
    return [{k: v for k, v in row.items() if k not in blocked} for row in rows]
