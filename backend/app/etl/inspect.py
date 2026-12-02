"""Compare the REDCap data dictionary against our field map.

    python -m app.etl.inspect              # fetch from REDCap, report, cache
    python -m app.etl.inspect --cached     # re-report from the cached dictionary
    python -m app.etl.inspect --json       # machine-readable

Run this before the first live load. It answers three questions:

  1. Does the field map contradict what REDCap says?  (fatal, blocks a load)
  2. Which identifiers does REDCap flag that we don't document?
  3. What is in the project that we are silently leaving behind?

The dictionary contains no patient data, so this is safe to run and to review
before any record is exported.
"""
from __future__ import annotations

import argparse
import json
import sys

from app.mapping import get_mapping
from app.etl import metadata


def _section(title: str, rows: list[str], empty: str) -> None:
    print(f"\n{title}")
    print("-" * len(title))
    if not rows:
        print(f"  {empty}")
        return
    for row in rows:
        print(f"  {row}")


def _check_outcome(mapping, meta: dict[str, metadata.FieldMeta]) -> list[str]:
    """The survival event has to match the project's actual vocabulary.

    Getting this wrong is silent and total: every subject censors, every curve
    goes flat, and nothing errors. Worth a hard check.
    """
    cfg = mapping.outcome or {}
    field = cfg.get("event_from")
    if not field:
        return []
    if field not in meta:
        return [f"outcome.event_from: {field!r} is not in the data dictionary"]
    options = {
        label.strip().lower()
        for part in meta[field].choices.split("|")
        if (label := part.partition(",")[2].strip())
    }
    if not options:
        return []
    wanted = {str(v).strip().lower() for v in cfg.get("event_values", [])}
    if not (wanted & options):
        return [
            f"outcome.event_values {sorted(cfg.get('event_values', []))} matches none "
            f"of {field}'s values {sorted(meta[field].choices.split('|')[i].partition(',')[2].strip() for i in range(len(meta[field].choices.split('|'))))}. "
            f"Every subject would censor and every survival curve would be flat."
        ]
    return []


def report(meta: dict[str, metadata.FieldMeta]) -> int:
    rec = metadata.reconcile(meta)
    blocked = metadata.blocked_fields(meta)
    flagged = [f for f in meta.values() if f.identifier]
    dates = [f for f in meta.values() if f.is_date]

    mapping = get_mapping()
    requested = mapping.requested_fields()
    print(f"Project: {mapping.name}")
    print(f"Mapping: {mapping.path}")
    print(f"Data dictionary: {len(meta)} fields; we request {len(requested)}")
    print(f"  flagged as identifiers by REDCap : {len(flagged)}")
    print(f"  validated as dates               : {len(dates)}")
    print(f"  blocked before the transform     : {len(blocked)}")
    print(f"  refused by name in the mapping   : {len(mapping.never_request)}")

    outcome_problems = _check_outcome(mapping, meta)
    _section(
        "FATAL -- the mapping contradicts the dictionary",
        rec.fatal + outcome_problems,
        "none. The map does not pass through anything REDCap calls an identifier or a date.",
    )
    _section(
        "Flagged by REDCap but not in our DROP list",
        [f"{n}  ({meta[n].label[:60]})" for n in rec.flagged_not_dropped],
        "none. Every flagged identifier is either refused or declared.",
    )
    _section(
        "Requested but flagged as an identifier (must be declared derive/publish)",
        [f"{n}  ({meta[n].label[:50]})" for n in requested
         if n in meta and meta[n].identifier
         and n not in mapping.derived() and n not in mapping.published()],
        "none.",
    )
    _section(
        "In our map but ABSENT from REDCap  (these columns will be null)",
        rec.mapped_but_absent,
        "none. Every field we reference exists in the project.",
    )
    _section(
        "Present in REDCap but unmapped  (silently left behind)",
        [
            f"{'[ID] ' if is_id else '     '}{n}  ({label})"
            for n, label, is_id in rec.unmapped
        ],
        "none. Every field in the project is accounted for.",
    )

    print(f"\nMapped and present: {len(rec.ok)} fields")

    if rec.fatal or outcome_problems:
        print("\nRESULT: a live load will refuse to run until the mapping is fixed.")
        return 1
    if rec.flagged_not_dropped or rec.mapped_but_absent:
        print("\nRESULT: safe to load, but the map should be tightened -- see above.")
        return 0
    print("\nRESULT: the field map and the data dictionary agree.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cached", action="store_true", help="use the cached dictionary")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of a report")
    args = parser.parse_args()

    if args.cached:
        raw = metadata.load_cache()
        if raw is None:
            print(f"No cached dictionary at {metadata.CACHE_PATH}. Run without --cached first.")
            return 1
    else:
        raw = metadata.fetch()
        metadata.save_cache(raw)
        print(f"Cached the dictionary to {metadata.CACHE_PATH}\n")

    meta = metadata.parse(raw)

    if args.json:
        rec = metadata.reconcile(meta)
        print(json.dumps({
            "fields": len(meta),
            "blocked": sorted(metadata.blocked_fields(meta)),
            "fatal": rec.fatal,
            "flagged_not_dropped": rec.flagged_not_dropped,
            "mapped_but_absent": rec.mapped_but_absent,
            "unmapped": [
                {"field": n, "label": l, "identifier": i} for n, l, i in rec.unmapped
            ],
        }, indent=2))
        return 1 if rec.fatal else 0

    return report(meta)


if __name__ == "__main__":
    sys.exit(main())
