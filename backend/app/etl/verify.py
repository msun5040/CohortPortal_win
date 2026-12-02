"""Post-load audit: prove the portal database holds no identifiers.

This runs after every load. It is a backstop, not the control -- the control
is that PHI is never written in the first place. But a backstop that reads
the actual database catches the case the transform was changed and the field
map was not.
"""
from __future__ import annotations

import re

from sqlalchemy import inspect, text

from app.db.session import engine
from app.mapping import get_mapping

# Patterns that should never appear in a value anywhere in the research tables.
PATTERNS: list[tuple[str, re.Pattern]] = [
    ("calendar date", re.compile(r"\b(19|20)\d{2}[-/]\d{1,2}[-/]\d{1,2}\b")),
    ("US date", re.compile(r"\b\d{1,2}/\d{1,2}/(19|20)\d{2}\b")),
    ("MRN-like token", re.compile(r"\b(?:BWH|DFCI|MRN|DF)[-_ ]?\d{5,}\b", re.IGNORECASE)),
    ("accession", re.compile(r"\b[SO]P?\d{2}-\d{3,}\b")),
    ("Broad specimen id", re.compile(r"\bSM-[A-Z0-9]{4,}\b")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("email", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")),
]

RESEARCH_TABLES = ["subjects", "events"]
# Nothing is exempt. subjects.subject_id is the published REDCap record number,
# so scanning it is the standing check that record ids really are arbitrary
# auto-numbers: an MRN-keyed project would trip the MRN pattern here.
EXEMPT_COLUMNS: set[tuple[str, str]] = set()


def audit() -> list[str]:
    """Return a list of findings. Empty list means clean."""
    findings: list[str] = []
    inspector = inspect(engine)
    existing = set(inspector.get_table_names())

    with engine.connect() as conn:
        for table in RESEARCH_TABLES:
            if table not in existing:
                continue
            columns = inspector.get_columns(table)

            # 1. No column may be named after a dropped source field.
            refused = get_mapping().never_request
            for col in columns:
                if col["name"] in refused:
                    findings.append(
                        f"{table}.{col['name']}: column named after a refused field "
                        f"({refused[col['name']]})"
                    )

            # 2. No text value may match an identifier pattern.
            text_cols = [
                c["name"]
                for c in columns
                if any(t in str(c["type"]).upper() for t in ("CHAR", "TEXT", "JSON"))
                if (table, c["name"]) not in EXEMPT_COLUMNS
            ]
            for col in text_cols:
                rows = conn.execute(
                    text(
                        f"SELECT DISTINCT \"{col}\" FROM \"{table}\" "
                        f"WHERE \"{col}\" IS NOT NULL LIMIT 5000"
                    )
                ).fetchall()
                for (value,) in rows:
                    for label, pattern in PATTERNS:
                        if pattern.search(str(value)):
                            findings.append(
                                f"{table}.{col}: {label} in value {str(value)[:60]!r}"
                            )
                            break

            # 3. Ages must be capped.
            if table == "subjects":
                over = conn.execute(
                    text("SELECT COUNT(*) FROM subjects "
                         "WHERE CAST(json_extract(attrs, '$.age_at_diagnosis') AS INTEGER) > 90")
                ).scalar()
                if over:
                    findings.append(f"subjects.age_at_diagnosis: {over} rows above the 90+ cap")

    return findings
