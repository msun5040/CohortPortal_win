"""Load REDCap into the portal database.

    python -m app.etl.load --synthetic          # 420 invented subjects
    python -m app.etl.load --live               # real export, needs a token
    python -m app.etl.load --live --dry-run     # transform + audit, no write

The load is idempotent: a subject is matched on its subject_id (the REDCap
record number), so a re-run updates in place and converges after a correction
upstream.
"""
from __future__ import annotations

import argparse
import sys

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import models
from app.db.session import SessionLocal, engine, init_db
from app.etl import verify
from app.etl.deident import SubjectRec, transform_export


def _upsert(db: Session, rec: SubjectRec) -> models.Subject:
    subject = db.scalar(
        select(models.Subject).where(models.Subject.subject_id == rec.subject_id)
    )
    if subject is None:
        subject = models.Subject(subject_id=rec.subject_id)
        db.add(subject)
        db.flush()

    subject.site = rec.site
    subject.index_year = rec.index_year
    subject.survival_days = rec.survival_days
    subject.survival_event = rec.survival_event
    subject.attrs = rec.attrs

    # Events are replaced wholesale. They are small, and de-identification
    # removes the only natural per-event key (the accession number), so a
    # diff-based merge would need an invented one that could drift.
    db.execute(delete(models.Event).where(models.Event.subject_pk == subject.id))
    for event in rec.events:
        db.add(models.Event(
            subject_pk=subject.id,
            event_id=f"{rec.subject_id}-{event.kind}-{event.seq}",
            kind=event.kind,
            seq=event.seq,
            start_day=event.start_day,
            end_day=event.end_day,
            attrs=event.attrs,
        ))
    return subject


# A load that suddenly sees far fewer records than the portal holds is much
# more likely to be a partial export than a mass withdrawal. Deleting on that
# basis would be unrecoverable, so it stops instead.
MIN_RETAINED_FRACTION = 0.9


def _remove_departed(db: Session, seen: set[str]) -> int:
    """Delete subjects that no longer appear in the source export.

    Without this a record withdrawn or deleted in REDCap would live in the
    portal forever -- a consent problem, not just untidiness.
    """
    existing = set(db.scalars(select(models.Subject.subject_id)).all())
    departed = existing - seen
    if not departed:
        return 0

    retained = len(seen & existing) / len(existing) if existing else 1.0
    if retained < MIN_RETAINED_FRACTION:
        raise RuntimeError(
            f"this export accounts for only {retained:.0%} of the {len(existing)} "
            f"subjects already loaded, which would delete {len(departed)}. That looks "
            f"like a partial export rather than a withdrawal. Refusing; re-run, and "
            f"if the drop is real, lower MIN_RETAINED_FRACTION deliberately."
        )
    db.execute(
        delete(models.Subject).where(models.Subject.subject_id.in_(departed))
    )
    return len(departed)


def _reset_research_tables() -> None:
    """Drop and recreate only the de-identified research tables.

    Deleting the database file would take the accounts, API keys, saved
    cohorts, and the query log with it -- they live in the same SQLite file.
    Those are operational records, not research data, and a reload of the
    research data has no business destroying them.

    Children first, so foreign keys are satisfied on the way down.
    """
    for table in (models.Event, models.Subject):
        table.__table__.drop(bind=engine, checkfirst=True)
    print("[reset] dropped the research tables; accounts, keys, cohorts and the log are untouched")


def run(
    source: str,
    dry_run: bool = False,
    limit: int | None = None,
    skip_metadata: bool = False,
    reset: bool = False,
) -> int:
    if source == "synthetic":
        from app.etl.synthetic import generate

        rows = generate()
        print(f"[synthetic] generated {len(rows)} REDCap-shaped rows")
    else:
        from app.etl import metadata
        from app.etl.deident import strip_blocked
        from app.etl.redcap_client import export_records

        # The data dictionary comes first. It carries no patient data, and it
        # decides what the record export is even allowed to hand the transform.
        if skip_metadata:
            print("[metadata] SKIPPED -- the identifier gate is not enforced this run")
            blocked: set[str] = set()
        else:
            raw_dictionary = metadata.fetch()
            metadata.save_cache(raw_dictionary)
            meta = metadata.parse(raw_dictionary)
            report = metadata.reconcile(meta)
            if report.fatal:
                print("\n[metadata] FAILED -- the field map contradicts the data dictionary:")
                for line in report.fatal:
                    print(f"  - {line}")
                print("\nFix config/project.yml before loading.")
                return 1
            blocked = metadata.blocked_fields(meta)
            print(
                f"[metadata] {len(meta)} fields; {len(blocked)} flagged as identifiers "
                f"and blocked; {len(report.unmapped)} present but unmapped"
            )

        rows = export_records()
        print(f"[live] fetched {len(rows)} rows from REDCap")
        rows = strip_blocked(rows, blocked)

    subjects = transform_export(rows)
    if limit:
        subjects = subjects[:limit]
    print(f"[deident] transformed {len(subjects)} subjects")

    if dry_run:
        print("[dry-run] nothing written")
        return 0

    if reset:
        _reset_research_tables()

    init_db()
    removed = 0
    with SessionLocal() as db:
        for rec in subjects:
            _upsert(db, rec)
        if source != "synthetic" and not reset:
            removed = _remove_departed(db, {s.subject_id for s in subjects})
        db.commit()
    if removed:
        print(f"[load] removed {removed} subjects no longer present in the source")
    print(f"[load] wrote {len(subjects)} subjects to {settings.resolved_database_url()}")

    findings = verify.audit()
    if findings:
        print("\n[audit] FAILED -- possible identifiers in the portal database:")
        for finding in findings[:40]:
            print(f"  - {finding}")
        print("\nThe portal database is not safe to expose. Fix the transform and reload.")
        return 1

    print("[audit] clean -- no identifier patterns found in the research tables")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Load REDCap into the portal database")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--synthetic", action="store_true", help="use invented data")
    group.add_argument("--live", action="store_true", help="export from REDCap")
    parser.add_argument("--dry-run", action="store_true", help="transform and audit only")
    parser.add_argument("--limit", type=int, help="cap subjects, for a smoke test")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="drop the research tables first (keeps accounts, keys, cohorts, log)",
    )
    parser.add_argument(
        "--skip-metadata",
        action="store_true",
        help="skip the data dictionary check (disables the identifier gate)",
    )
    args = parser.parse_args()

    return run(
        "synthetic" if args.synthetic else "live",
        dry_run=args.dry_run,
        limit=args.limit,
        skip_metadata=args.skip_metadata,
        reset=args.reset,
    )


if __name__ == "__main__":
    sys.exit(main())
