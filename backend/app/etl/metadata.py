"""The REDCap data dictionary, and what it tells us about identifiers.

REDCap projects annotate each field with an `identifier` flag -- the "Identifier?"
checkbox in the designer. That flag is authoritative in a way our hand-written
DROP list can never be: it is maintained by whoever builds the project, and it
covers fields added after this code was written.

So it becomes a gate of its own, ahead of the field map:

    identifier == "y"  ->  stripped from the export before the transform runs

with the exceptions the mapping declares (`derive:` and `publish:`), which
are read and converted rather than stored as-is.

The flag is a manual annotation, so it is treated as *additive* to DROP, never
as a replacement. Projects routinely under-flag -- dates in particular are
often left unchecked even though a date finer than a year is a Safe Harbor
identifier. Hence the separate date-validation check below.

The dictionary itself contains no patient data: field names, labels, types,
validation rules, and choice lists only. It is safe to fetch and to cache
before any record export.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from app.config import REPO_ROOT, settings
from app.mapping import get_mapping

CACHE_PATH = REPO_ROOT / "data" / "redcap_dictionary.json"

# Structural columns REDCap adds to a flat export. They are not in the data
# dictionary and must never be stripped.
STRUCTURAL = {"redcap_repeat_instrument", "redcap_repeat_instance", "redcap_event_name"}


@dataclass(frozen=True)
class FieldMeta:
    name: str
    form: str
    field_type: str
    label: str
    validation: str
    identifier: bool
    choices: str

    @property
    def is_date(self) -> bool:
        """True when REDCap validates this field as a date or datetime.

        A second authoritative signal. Any date field that survives to the
        portal as a stored value would be a Safe Harbor violation regardless
        of whether someone remembered to tick the identifier box.
        """
        return self.validation.startswith(("date", "datetime"))


def fetch(forms: list[str] | None = None, timeout: int = 60) -> list[dict]:
    """Export the data dictionary. Metadata only -- no records.

    Fetches the *whole* dictionary by default rather than only the mapped
    forms: the point of reconciliation is to see what the project holds that
    we are not asking for, which needs the fields we do not map.
    """
    import requests

    from app.etl import redcap_client

    if not settings.redcap_api_token:
        raise RuntimeError(
            "REDCAP_API_TOKEN is not set. The data dictionary needs the same token "
            "as a record export, but returns no patient data."
        )

    payload: dict = {
        "token": settings.redcap_api_token,
        "content": "metadata",
        "format": "json",
        "returnFormat": "json",
    }
    if forms:
        payload["forms[]"] = list(forms)  # type: ignore[assignment]

    response = requests.post(
        redcap_client.api_url(),
        data=payload,
        timeout=timeout,
        verify=redcap_client.VERIFY_TLS,
    )
    if response.status_code != 200:
        raise RuntimeError(redcap_client.safe_error(response))
    data = response.json()
    if isinstance(data, dict) and "error" in data:
        raise RuntimeError(str(data["error"]))
    return data


def parse(rows: list[dict]) -> dict[str, FieldMeta]:
    """Data dictionary rows -> {field_name: FieldMeta}."""
    out: dict[str, FieldMeta] = {}
    for row in rows:
        name = (row.get("field_name") or "").strip()
        if not name:
            continue
        out[name] = FieldMeta(
            name=name,
            form=(row.get("form_name") or "").strip(),
            field_type=(row.get("field_type") or "").strip(),
            label=(row.get("field_label") or "").strip(),
            validation=(
                row.get("text_validation_type_or_show_slider_number") or ""
            ).strip().lower(),
            identifier=(row.get("identifier") or "").strip().lower() == "y",
            choices=(row.get("select_choices_or_calculations") or "").strip(),
        )
    return out


def save_cache(rows: list[dict], path: Path = CACHE_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    return path


def load_cache(path: Path = CACHE_PATH) -> list[dict] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# The gate
# --------------------------------------------------------------------------


def exempt_fields() -> set[str]:
    """Fields the gate must not strip, and why each category exists.

    * anything declared `derive:` in the mapping -- read and converted to
      something that is not an identifier. Every date offset comes from here.
      Real projects flag procedure and treatment dates as identifiers (this
      one does), so without this the gate would silently null every day
      offset in the portal.
    * anything declared `publish:` -- stored and served by explicit decision.
    * STRUCTURAL -- REDCap's own export columns, absent from the dictionary.

    An exemption widens what may be *read*, never what may be stored: the
    audit still scans whatever the transform produces.
    """
    mapping = get_mapping()
    return mapping.derived() | mapping.published() | STRUCTURAL


def blocked_fields(meta: dict[str, FieldMeta]) -> set[str]:
    """Fields to strip from every exported row before the transform sees them.

    Everything REDCap flags as an identifier, minus the fields we are entitled
    to read (see exempt_fields). A field in this set cannot reach the
    transform even if the field map is wrong about it.
    """
    return {name for name, f in meta.items() if f.identifier and name not in exempt_fields()}


def _all_mapped() -> dict[str, str]:
    """Every source field the mapping stores as-is, -> its portal key."""
    return {
        r.source: r.key
        for r in get_mapping().all_rules()
        if r.stored and not r.derive
    }


@dataclass
class Reconciliation:
    """How our field map compares to what REDCap actually says."""

    passthrough_identifiers: list[tuple[str, str]]   # FATAL
    passthrough_dates: list[tuple[str, str]]         # FATAL
    flagged_not_dropped: list[str]                   # tighten DROP
    flagged_but_derived: list[str]                   # read then converted; fine
    mapped_but_absent: list[str]                     # our guess was wrong
    unmapped: list[tuple[str, str, bool]]            # what we leave behind
    ok: list[str]

    @property
    def fatal(self) -> list[str]:
        out = [
            f"{name}: REDCap flags this as an identifier, but the field map "
            f"passes it through to {dest!r}"
            for name, dest in self.passthrough_identifiers
        ]
        out += [
            f"{name}: REDCap validates this as a date, but the field map passes "
            f"it through to {dest!r} instead of deriving an offset"
            for name, dest in self.passthrough_dates
        ]
        return out


def reconcile(meta: dict[str, FieldMeta]) -> Reconciliation:
    mapping = get_mapping()
    mapped = _all_mapped()
    derived = mapping.derived()
    dropped = set(mapping.never_request)

    passthrough_identifiers = [
        (name, dest) for name, dest in mapped.items()
        if name in meta and meta[name].identifier
    ]
    passthrough_dates = [
        (name, dest) for name, dest in mapped.items()
        if name in meta and meta[name].is_date
    ]
    flagged_not_dropped = sorted(
        name for name, f in meta.items()
        if f.identifier and name not in dropped and name not in exempt_fields()
    )
    flagged_but_derived = sorted(
        name for name, f in meta.items() if f.identifier and name in derived
    )
    mapped_but_absent = sorted(
        name for name in (set(mapped) | derived | dropped) if name not in meta
    )
    known = set(mapped) | derived | dropped | mapping.published()
    unmapped = sorted(
        (name, f.label[:70], f.identifier)
        for name, f in meta.items()
        if name not in known and name not in STRUCTURAL
    )
    ok = sorted(name for name in mapped if name in meta)

    return Reconciliation(
        passthrough_identifiers=sorted(passthrough_identifiers),
        passthrough_dates=sorted(passthrough_dates),
        flagged_not_dropped=flagged_not_dropped,
        flagged_but_derived=flagged_but_derived,
        mapped_but_absent=mapped_but_absent,
        unmapped=unmapped,
        ok=ok,
    )
