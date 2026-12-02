"""The de-identification contract, against the generic pipeline.

The fixture below is a small self-contained project mapping plus REDCap rows
that match it. Nothing here depends on config/project.yml, so these tests
assert the *pipeline's* guarantees rather than one study's field names.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings  # noqa: E402
from app.etl import verify  # noqa: E402
from app.etl.deident import strip_blocked, transform_export, transform_record  # noqa: E402
from app.mapping import MappingError, load  # noqa: E402

MAPPING_YAML = """
project: {name: Test Study, id_prefix: "99-000"}
subject_id:
  from: record_num
  parse: '^(?P<site>[A-Za-z]+)[_-]0*(?P<number>\\d+)$'
  format: "{id_prefix}-{number}"
  site_field: enrolling_site
  on_collision: fail
index_date:
  from: dx_date
  fallback: [scan_date]
instruments:
  subject: {form: demographics, repeating: false}
  procedure: {form: procedures, labels: ["procedures", "Procedures"], render: point, title: Procedures}
  drug: {form: drugs, labels: ["drugs", "Drugs"], render: span, title: Drugs}
outcome:
  duration_from: [death_day, last_contact_day]
  event_from: vital_status
  event_values: [Deceased]
views: {overview: [dx], stratify_by: [dx], histogram: age, table: [subject_id, dx]}
fields:
  subject:
    record_num: {publish: true, to: subject_id, label: Subject}
    sex_field: {to: sex, label: Sex, group: Demographics}
    dx_field: {to: dx, label: Diagnosis, group: Disease}
    age_years: {derive: age, to: age, label: Age, group: Demographics}
    dob: {derive: age_fallback}
    death_date: {derive: day_offset, to: death_day}
    last_seen: {derive: day_offset, to: last_contact_day}
    vital: {to: vital_status, label: Vital status, group: Outcome}
  procedure:
    proc_date: {derive: day_offset, to: start_day}
    proc_type: {to: proc_type, label: Procedure type, group: Procedures}
    imaged: {derive: bool, to: has_image, label: Imaging available, group: Material}
    scanned: {derive: bool, to: has_image, label: Scanned, group: Material}
  drug:
    agent_name: {to: agent, label: Agent, group: Treatment}
    start: {derive: day_offset, to: start_day}
    stop: {derive: day_offset, to: end_day}
never_request:
  patient_name: name
  mrn: medical record number
  accession: pathology accession
"""

ROWS = [
    {
        "record_num": "BWH_1234", "redcap_repeat_instrument": "",
        # identifiers that must not survive
        "patient_name": "Jane Doe", "mrn": "BWH-00112233", "dob": "1968-04-12",
        # values that should
        "sex_field": "Female", "dx_field": "Glioblastoma", "age_years": "53",
        "dx_date": "2022-03-15", "death_date": "", "last_seen": "2024-11-01",
        "vital": "Deceased",
    },
    {
        "record_num": "BWH_1234", "redcap_repeat_instrument": "Procedures",
        "proc_date": "2022-03-18", "proc_type": "Resection",
        "accession": "S22-12345", "imaged": "No", "scanned": "Yes",
    },
    {
        "record_num": "BWH_1234", "redcap_repeat_instrument": "Drugs",
        "agent_name": "Temozolomide", "start": "2022-04-20", "stop": "2022-10-15",
    },
]

IDENTIFIERS = ["Jane", "Doe", "1968-04-12", "BWH-00112233", "S22-12345",
               "2022-03-15", "2024-11-01", "2022-03-18", "2022-04-20"]


def mapping():
    path = Path(tempfile.gettempdir()) / "cohortportal_test_mapping.yml"
    path.write_text(MAPPING_YAML, encoding="utf-8")
    return load(path)


def flatten(subject) -> str:
    parts = [str(subject.subject_id), str(subject.site), str(subject.index_year)]
    parts += [f"{k}={v}" for k, v in subject.attrs.items()]
    for e in subject.events:
        parts += [str(e.start_day), str(e.end_day)]
        parts += [f"{k}={v}" for k, v in e.attrs.items()]
    return " | ".join(parts)


def test_no_identifier_survives():
    blob = flatten(transform_record(ROWS, mapping()))
    for identifier in IDENTIFIERS:
        assert identifier not in blob, f"{identifier!r} survived de-identification"


def test_subject_id_is_reformatted_and_site_kept():
    s = transform_record(ROWS, mapping())
    assert s.subject_id == "99-000-1234"
    assert s.site == "BWH"
    assert s.attrs["enrolling_site"] == "BWH", "the reformat must not lose the site"


def test_dates_become_offsets():
    s = transform_record(ROWS, mapping())
    proc = next(e for e in s.events if e.kind == "procedure")
    drug = next(e for e in s.events if e.kind == "drug")
    assert proc.start_day == 3          # 2022-03-15 -> 2022-03-18
    assert drug.start_day == 36
    assert drug.end_day == 214
    assert s.index_year == 2022, "only the year of the index date survives"


def test_outcome_is_built_from_the_mapping():
    s = transform_record(ROWS, mapping())
    # death_date is blank, so it falls through to last_contact_day
    assert s.survival_days == 962
    assert s.survival_event == 1, "vital 'Deceased' is in event_values"


def test_age_is_capped():
    rows = [dict(ROWS[0], record_num="BWH_9", age_years="97")]
    s = transform_record(rows, mapping())
    assert s.attrs["age"] == 90
    assert s.attrs["age_group"] == "90+"


def test_age_falls_back_to_dob_only_when_missing():
    rows = [dict(ROWS[0], record_num="BWH_9", age_years="")]
    s = transform_record(rows, mapping())
    assert s.attrs["age"] == 53, "derived from dob and the index date"
    assert "1968" not in str(s.attrs), "the dob itself must not be stored"


def test_two_sources_for_one_boolean_are_ORed():
    s = transform_record(ROWS, mapping())
    proc = next(e for e in s.events if e.kind == "procedure")
    # imaged=No, scanned=Yes -> the fact is true
    assert proc.attrs["has_image"] is True


def test_unmapped_fields_are_not_stored():
    rows = [dict(ROWS[0], surprise_field="something new")]
    s = transform_record(rows, mapping())
    assert "surprise_field" not in s.attrs
    assert "something new" not in flatten(s)


def test_event_counts_are_generated_without_configuration():
    s = transform_record(ROWS, mapping())
    assert s.attrs["n_procedure"] == 1
    assert s.attrs["n_drug"] == 1


def test_colliding_record_numbers_fail_rather_than_merge():
    rows = ROWS + [dict(ROWS[0], record_num="MGH_1234")]
    raised = False
    try:
        transform_export(rows, mapping())
    except ValueError as exc:
        raised = "would be merged" in str(exc)
    assert raised, "two records mapping to one id must fail the load"


def test_unparseable_record_number_is_rejected():
    rows = [dict(ROWS[0], record_num="no-site-here")]
    raised = False
    try:
        transform_record(rows, mapping())
    except MappingError:
        raised = True
    assert raised


def test_strip_blocked_removes_fields_before_mapping():
    blocked = {"patient_name", "mrn"}
    stripped = strip_blocked(ROWS, blocked)
    flat = " ".join(k for row in stripped for k in row)
    assert "patient_name" not in flat and "mrn" not in flat
    assert ROWS[0].get("patient_name") == "Jane Doe", "must not mutate the caller"


def test_subject_id_stays_in_scope_for_the_audit():
    """Publishing the record number is only safe while ids are arbitrary."""
    assert ("subjects", "subject_id") not in verify.EXEMPT_COLUMNS
    tripped = any(
        p.search("99-000-BWH-00112233") for label, p in verify.PATTERNS
        if label == "MRN-like token"
    )
    assert tripped


def test_missing_index_date_does_not_lose_the_subject():
    rows = [dict(ROWS[0], dx_date="", scan_date="")]
    s = transform_record(rows, mapping())
    assert s is not None
    assert s.index_year is None and s.survival_days is None
    assert s.attrs["dx"] == "Glioblastoma", "clinical values still load"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for t in tests:
        try:
            t(); print(f"  PASS  {t.__name__}")
        except AssertionError as e:
            failed += 1; print(f"  FAIL  {t.__name__}: {e}")
        except Exception as e:  # noqa: BLE001
            failed += 1; print(f"  ERROR {t.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(tests)-failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
