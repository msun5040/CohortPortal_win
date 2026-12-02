"""Loads the project mapping.

All REDCap-specific knowledge -- field names, the record-id convention, which
date is day zero -- lives in config/project.yml. This module reads it and
exposes it to the pipeline. Nothing below knows what a glioma is.

To point the portal at a different REDCap project, write a different YAML
file. No code changes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field as dc_field
from functools import lru_cache
from pathlib import Path

import yaml

from app.config import REPO_ROOT, settings

DEFAULT_PATH = REPO_ROOT / "config" / "project.yml"

Scope = str  # "subject" | "specimen" | "treatment" | "radiation"


class MappingError(ValueError):
    pass


@dataclass(frozen=True)
class FieldRule:
    source: str          # REDCap variable name
    scope: Scope
    to: str | None = None       # core portal column
    extra: str | None = None    # key inside the JSON extras column
    derive: str | None = None   # day_offset | age | age_fallback | bool | int | year
    publish: bool = False       # an identifier published by explicit decision
    label: str | None = None
    group: str | None = None
    unit: str | None = None

    @property
    def key(self) -> str | None:
        """The portal name this field is stored under."""
        return self.to or self.extra

    @property
    def stored(self) -> bool:
        """False for values read and thrown away (dob -> age)."""
        return bool(self.to or self.extra)

    @property
    def queryable(self) -> bool:
        return self.stored and bool(self.label)


@dataclass
class SubjectIdRule:
    source: str
    pattern: re.Pattern | None
    template: str
    site_field: str | None
    on_collision: str
    id_prefix: str
    exclude: list[re.Pattern] = dc_field(default_factory=list)
    site_aliases: dict[str, str] = dc_field(default_factory=dict)

    def is_excluded(self, record_num: str) -> bool:
        """True for rows that are not patients -- test records, import artifacts."""
        raw = str(record_num).strip()
        return any(p.search(raw) for p in self.exclude)

    def apply(self, record_num: str) -> tuple[str, str | None]:
        """record_num -> (subject_id, site). Raises MappingError if unparseable."""
        raw = str(record_num).strip()
        if self.pattern is None:
            return self.template.format(id_prefix=self.id_prefix, number=raw), None
        m = self.pattern.match(raw)
        if not m:
            raise MappingError(
                f"record number {raw!r} does not match the configured pattern "
                f"{self.pattern.pattern!r}. Fix subject_id.parse in project.yml, "
                f"or correct the record in REDCap."
            )
        parts = m.groupdict()
        subject_id = self.template.format(id_prefix=self.id_prefix, **parts)
        site = parts.get("site")
        if site:
            site = site.upper()
            site = self.site_aliases.get(site, site)
        return subject_id, site


@dataclass
class ProjectMapping:
    name: str
    short_name: str
    id_prefix: str
    subject_id: SubjectIdRule
    index_date_from: str
    index_date_fallback: list[str]
    keep_year_as: str | None
    instruments: dict[Scope, dict]
    rules: dict[Scope, dict[str, FieldRule]]
    never_request: dict[str, str]
    rollups: dict[str, dict]
    outcome: dict
    views: dict
    synthetic: dict
    path: Path

    # -- the sets the ETL and the identifier gate need ------------------

    def all_rules(self) -> list[FieldRule]:
        return [r for scope in self.rules.values() for r in scope.values()]

    def requested_fields(self) -> list[str]:
        """The explicit REDCap export allowlist.

        Default deny: a field absent from the mapping is never requested, so
        it cannot reach the transform however it is flagged. This is what
        stops a piping field like `piped_phi` -- which interpolates MRNs into
        its own label and carries no identifier flag -- from ever arriving.
        """
        names = {r.source for r in self.all_rules()}
        names.add(self.subject_id.source)
        names.add(self.index_date_from)
        names.update(self.index_date_fallback)
        return sorted(names - set(self.never_request))

    def derived(self) -> set[str]:
        return {r.source for r in self.all_rules() if r.derive}

    def published(self) -> set[str]:
        return {r.source for r in self.all_rules() if r.publish}

    def labels_for(self, scope: Scope) -> set[str]:
        cfg = self.instruments.get(scope, {})
        return set(cfg.get("labels") or [cfg.get("form", scope)])

    def source_for(self, key: str, scope: Scope = "subject") -> str | None:
        """Portal key -> the REDCap field it came from."""
        for rule in self.rules_for(scope).values():
            if rule.key == key:
                return rule.source
        return None

    def rules_for(self, scope: Scope) -> dict[str, FieldRule]:
        return self.rules.get(scope, {})

    def event_kinds(self) -> list[Scope]:
        """Every instrument that produces events (everything but the subject)."""
        return [k for k, cfg in self.instruments.items() if cfg.get("repeating") is not False]

    def kind_for_label(self, label: str) -> Scope | None:
        """Map a REDCap repeat-instrument label to an instrument key.

        Exports carry either the machine name or the display label depending
        on project settings, so both are accepted.
        """
        wanted = label.strip().lower()
        for kind in self.event_kinds():
            names = {str(n).strip().lower() for n in self.labels_for(kind)}
            names.add(str(self.instruments[kind].get("form", kind)).strip().lower())
            if wanted in names:
                return kind
        return None

    def instrument(self, kind: Scope) -> dict:
        return self.instruments.get(kind, {})

    def rollup_specs(self) -> list[tuple[str, str, str, str, str, str]]:
        """(key, kind, source_key, agg, label, group) for each declared rollup."""
        out = []
        for key, cfg in self.rollups.items():
            source = str(cfg.get("from", ""))
            kind, _, source_key = source.partition(".")
            if not kind or not source_key:
                raise MappingError(
                    f"rollups.{key}.from must look like '<instrument>.<field>', got {source!r}"
                )
            out.append((key, kind, source_key, cfg.get("agg", "first"),
                        cfg.get("label", key), cfg.get("group", "Other")))
        return out

    def queryable_rules(self) -> list[FieldRule]:
        """Every field the filter UI and the query API may address."""
        return [r for r in self.all_rules() if r.queryable]


def _parse_rules(raw: dict) -> dict[Scope, dict[str, FieldRule]]:
    out: dict[Scope, dict[str, FieldRule]] = {}
    valid_derive = {"day_offset", "age", "age_fallback", "bool", "int", "year"}
    for scope, fields in (raw or {}).items():
        out[scope] = {}
        for source, spec in (fields or {}).items():
            spec = spec or {}
            derive = spec.get("derive")
            if derive is not None and derive not in valid_derive:
                raise MappingError(
                    f"{scope}.{source}: unknown derive {derive!r}; "
                    f"expected one of {sorted(valid_derive)}"
                )
            if spec.get("to") and spec.get("extra"):
                raise MappingError(
                    f"{scope}.{source}: set either 'to' (a core column) or "
                    f"'extra' (a key in the extras blob), not both"
                )
            out[scope][source] = FieldRule(
                source=source, scope=scope,
                to=spec.get("to"), extra=spec.get("extra"),
                derive=derive, publish=bool(spec.get("publish")),
                label=spec.get("label"), group=spec.get("group"),
                unit=spec.get("unit"),
            )
    return out


def load(path: Path | str = DEFAULT_PATH) -> ProjectMapping:
    path = Path(path)
    if not path.exists():
        raise MappingError(f"No project mapping at {path}.")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    project = raw.get("project") or {}
    prefix = str(project.get("id_prefix") or "")

    sid = raw.get("subject_id") or {}
    if not sid.get("from"):
        raise MappingError("subject_id.from is required")
    pattern = re.compile(sid["parse"]) if sid.get("parse") else None
    id_rule = SubjectIdRule(
        source=sid["from"],
        pattern=pattern,
        template=sid.get("format", "{id_prefix}-{number}"),
        site_field=sid.get("site_field"),
        on_collision=sid.get("on_collision", "fail"),
        id_prefix=prefix,
        exclude=[re.compile(p, re.IGNORECASE) for p in (sid.get("exclude") or [])],
        site_aliases={str(k).upper(): str(v).upper()
                      for k, v in (sid.get("site_aliases") or {}).items()},
    )

    idx = raw.get("index_date") or {}
    if not idx.get("from"):
        raise MappingError("index_date.from is required -- it defines day zero")

    mapping = ProjectMapping(
        name=project.get("name", "Portal"),
        short_name=project.get("short_name") or project.get("name", "Portal").split()[0],
        id_prefix=prefix,
        subject_id=id_rule,
        index_date_from=idx["from"],
        index_date_fallback=list(idx.get("fallback") or []),
        keep_year_as=idx.get("keep_year_as"),
        instruments=raw.get("instruments") or {},
        rules=_parse_rules(raw.get("fields")),
        never_request=raw.get("never_request") or {},
        rollups=raw.get("rollups") or {},
        outcome=raw.get("outcome") or {},
        views=raw.get("views") or {},
        synthetic=raw.get("synthetic") or {},
        path=path,
    )

    overlap = {r.source for r in mapping.all_rules()} & set(mapping.never_request)
    if overlap:
        raise MappingError(
            f"these fields are both mapped and in never_request: {sorted(overlap)}. "
            f"Decide which."
        )
    _validate_views(mapping)
    return mapping


def _validate_views(mapping: ProjectMapping) -> None:
    """Catch view selections the client cannot actually render.

    A subject has one row but many events, so a table column or a survival
    stratum has to be subject-scoped. Naming an event field there used to
    render an em dash in every row -- a silent wrong answer. Fail instead.
    """
    scopes: dict[str, str] = {}
    for rule in mapping.all_rules():
        if rule.key:
            scopes.setdefault(rule.key, rule.scope)
    # generated per-instrument counts, age buckets and declared rollups are
    # all subject-scoped
    for kind in mapping.event_kinds():
        scopes[f"n_{kind}"] = "subject"
    for rule in mapping.rules_for("subject").values():
        if rule.derive == "age" and rule.key:
            scopes[f"{rule.key}_group"] = "subject"
    for key in mapping.rollups:
        scopes[key] = "subject"
    for intrinsic in ("subject_id", "site", "index_year", "survival_days"):
        scopes[intrinsic] = "subject"

    problems: list[str] = []
    for section in ("table", "stratify_by"):
        for key in mapping.views.get(section, []) or []:
            scope = scopes.get(key)
            if scope is None:
                problems.append(f"views.{section}: {key!r} is not a mapped field")
            elif scope != "subject":
                problems.append(
                    f"views.{section}: {key!r} is recorded per {scope}, so it cannot "
                    f"be shown once per subject. Use a subject-level field."
                )
    histogram = mapping.views.get("histogram")
    if histogram and scopes.get(histogram) not in (None, "subject"):
        problems.append(
            f"views.histogram: {histogram!r} is recorded per {scopes[histogram]}"
        )
    if problems:
        raise MappingError("; ".join(problems))


@lru_cache
def get_mapping() -> ProjectMapping:
    configured = settings.project_mapping.strip()
    return load(Path(configured) if configured else DEFAULT_PATH)
