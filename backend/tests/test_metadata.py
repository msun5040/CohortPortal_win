"""The identifier gate, driven by REDCap's own data dictionary.

The fixture is a deliberately *imperfectly annotated* dictionary: names and
MRNs are flagged, the pathology accession is not, and the procedure date is
flagged even though it must be read to compute an offset. All three cases are
real -- the last one is taken from an actual project -- and each exercises a
different part of the gate.
"""
from __future__ import annotations

import ast
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.etl import metadata  # noqa: E402
from app.etl.deident import strip_blocked  # noqa: E402
from app.mapping import load  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_deident import MAPPING_YAML  # noqa: E402


def _f(name, identifier="", validation="", ftype="text", label="", form="demographics"):
    return {
        "field_name": name, "form_name": form, "field_type": ftype,
        "field_label": label or name, "identifier": identifier,
        "text_validation_type_or_show_slider_number": validation,
        "select_choices_or_calculations": "",
    }


DICTIONARY = [
    _f("record_num", identifier="y", label="Record Number"),
    _f("patient_name", identifier="y"),
    _f("mrn", identifier="y"),
    _f("dob", identifier="y", validation="date_ymd"),
    # flagged AND needed for an offset -- the case that broke the first version
    _f("proc_date", identifier="y", validation="date_ymd", form="procedures"),
    # an accession nobody remembered to flag
    _f("accession", form="procedures"),
    # flagged, unmapped, and unknown to us: the gate must still catch it
    _f("next_of_kin_phone", identifier="y", label="Next of kin phone"),
    _f("sex_field"), _f("dx_field"), _f("age_years", validation="integer"),
    _f("dx_date", validation="date_ymd"), _f("last_seen", validation="date_ymd"),
    _f("death_date", validation="date_ymd"), _f("vital"),
    _f("proc_type", form="procedures"), _f("imaged", ftype="yesno", form="procedures"),
    _f("scanned", ftype="yesno", form="procedures"),
    _f("agent_name", form="drugs"), _f("start", validation="date_ymd", form="drugs"),
    _f("stop", validation="date_ymd", form="drugs"),
]


def mapping():
    path = Path(tempfile.gettempdir()) / "cohortportal_test_mapping.yml"
    path.write_text(MAPPING_YAML, encoding="utf-8")
    return load(path)


def _blocked(monkeypatched=None):
    import app.etl.metadata as m
    original = m.get_mapping
    m.get_mapping = mapping  # type: ignore[assignment]
    try:
        return m.blocked_fields(m.parse(DICTIONARY))
    finally:
        m.get_mapping = original  # type: ignore[assignment]


def test_parse_reads_the_identifier_flag_and_date_validation():
    meta = metadata.parse(DICTIONARY)
    assert meta["patient_name"].identifier is True
    assert meta["sex_field"].identifier is False
    assert meta["proc_date"].is_date is True
    assert meta["age_years"].is_date is False


def test_flagged_identifiers_are_blocked():
    blocked = _blocked()
    assert {"patient_name", "mrn", "next_of_kin_phone"} <= blocked


def test_a_flagged_field_we_never_knew_about_is_still_blocked():
    """The whole point of reading REDCap's flag rather than our own list."""
    assert "next_of_kin_phone" not in mapping().never_request
    assert "next_of_kin_phone" in _blocked()


def test_derived_dates_are_not_blocked():
    """Regression: a flagged procedure date must survive to become an offset.

    Blocking it would silently null every day offset in the portal rather
    than failing, which is the worst kind of bug.
    """
    blocked = _blocked()
    assert "proc_date" not in blocked
    assert "dob" not in blocked, "read as the age fallback, never stored"


def test_published_identifier_is_not_blocked():
    assert "record_num" not in _blocked()


def test_the_mappings_refusal_list_still_earns_its_place():
    """The accession is unflagged in REDCap, so only never_request stops it."""
    meta = metadata.parse(DICTIONARY)
    assert meta["accession"].identifier is False
    assert "accession" not in _blocked()
    assert "accession" in mapping().never_request
    assert "accession" not in mapping().requested_fields()


def test_default_deny_the_export_asks_only_for_mapped_fields():
    requested = set(mapping().requested_fields())
    assert "next_of_kin_phone" not in requested
    assert "patient_name" not in requested
    assert {"sex_field", "dx_field", "proc_type", "agent_name"} <= requested


def test_strip_blocked_removes_them_before_the_transform():
    rows = [{"record_num": "BWH_1", "patient_name": "Jane", "sex_field": "Female"},
            {"record_num": "BWH_1", "next_of_kin_phone": "617-555-0100"}]
    stripped = strip_blocked(rows, _blocked())
    flat = " ".join(k for row in stripped for k in row)
    assert "patient_name" not in flat and "next_of_kin_phone" not in flat
    assert "record_num" in flat and "sex_field" in flat


def test_tls_verification_is_explicit_and_on():
    """requests defaults to verifying, but the default must not be load-bearing."""
    from app.etl import redcap_client
    assert redcap_client.VERIFY_TLS is True

    def code_only(path: Path) -> str:
        """Strip comments and docstrings -- prose about verify=False is fine."""
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.ClassDef, ast.Module)):
                doc = ast.get_docstring(node, clean=False)
                if doc and node.body and isinstance(node.body[0], ast.Expr):
                    node.body.pop(0)
        return ast.unparse(tree)

    here = Path(redcap_client.__file__).parent
    for name in ("redcap_client.py", "metadata.py"):
        source = code_only(here / name)
        assert "verify=False" not in source, f"{name} disables TLS verification"
        # every outbound call must pass verify explicitly
        for call in source.split("requests.post(")[1:]:
            assert "verify=" in call[:220], f"{name}: requests.post must pass verify"


def test_plain_http_endpoint_is_refused():
    """An http:// URL would send the token and records in cleartext."""
    from app.config import settings
    from app.etl import redcap_client

    original = settings.redcap_api_url
    try:
        for bad in ("http://redcap.example.org/api/", "ftp://x/", "redcap.example.org"):
            settings.redcap_api_url = bad
            raised = False
            try:
                redcap_client.api_url()
            except redcap_client.RedcapError:
                raised = True
            assert raised, f"{bad!r} should have been refused"
        settings.redcap_api_url = "https://redcap.example.org/api/"
        assert redcap_client.api_url() == "https://redcap.example.org/api/"
    finally:
        settings.redcap_api_url = original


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
