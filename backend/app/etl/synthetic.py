"""Synthetic REDCap rows, generated from the project's own data dictionary.

Nothing here is specific to a study. Field names, value vocabularies and the
instrument structure all come from the cached dictionary plus the mapping, so
pointing the portal at a different REDCap project produces sensible fake data
for that project with no code change.

The generator emits identifiers too -- names, MRNs, accessions, real calendar
dates -- because the point is to exercise the de-identification path and give
verify.audit() something it would catch if the transform regressed.
"""
from __future__ import annotations

import random
import re
from datetime import date, timedelta

from app.etl import metadata
from app.mapping import ProjectMapping, get_mapping

SITES = ["BWH", "MGH", "BCH"]
FIRST = ["Jane", "Robert", "Maria", "David", "Aisha", "Chen", "Luis", "Sarah", "Priya"]
LAST = ["Doe", "Alvarez", "Nguyen", "Okafor", "Bergstrom", "Patel", "Rossi", "Haddad"]

# How many rows each repeating instrument gets, and how far apart in days.
REPEATS = {"min": 1, "max": 3, "gap": (120, 900)}


def _choices(meta: metadata.FieldMeta) -> list[str]:
    """REDCap encodes choices as '1, Label | 2, Other Label'."""
    if not meta.choices:
        return []
    out = []
    for part in meta.choices.split("|"):
        _, _, label = part.strip().partition(",")
        label = label.strip()
        if label:
            out.append(label)
    return out


def _value(meta: metadata.FieldMeta, index: date, rng: random.Random):
    """A plausible value for one field, based on how it is defined."""
    if meta.field_type in ("dropdown", "radio", "checkbox"):
        options = _choices(meta)
        return rng.choice(options) if options else None
    if meta.field_type == "yesno":
        return rng.choice(["Yes", "No"])
    if meta.is_date:
        return (index + timedelta(days=rng.randint(-30, 2200))).strftime("%Y-%m-%d")
    if meta.validation in ("integer", "number"):
        return str(rng.randint(1, 60))
    if meta.field_type == "calc":
        return str(rng.randint(1, 90))
    return f"value-{rng.randint(100, 999)}"


def _apply_declared(rows: list[dict], mapping: ProjectMapping, rng: random.Random) -> None:
    """Overwrite generated values with the distributions the mapping declares.

    A demo instance needs its aggregates to match published figures exactly,
    not approximately, so counts are assigned by construction rather than
    sampled. `given` restricts a distribution to the subset matching another
    already-assigned field -- how a sequencing result applies only to the
    subgroup that was sequenced.
    """
    spec = mapping.synthetic.get("fields") or {}
    subject_rows = [r for r in rows if not r.get("redcap_repeat_instrument")]

    for key, cfg in spec.items():
        source = mapping.source_for(key, cfg.get("scope", "subject"))
        if source is None:
            print(f"[synthetic] {key!r} is declared but not mapped; skipping")
            continue

        scope = cfg.get("scope", "subject")
        pool_rows = (subject_rows if scope == "subject"
                     else [r for r in rows
                           if mapping.kind_for_label(str(r.get("redcap_repeat_instrument") or "")) == scope])
        subset = pool_rows
        given = cfg.get("given")

        # `counts_by` declares a separate distribution for each value of the
        # `given` field, so the joint table is reproduced -- not just the two
        # marginals. Without it, a driver could land on any diagnosis.
        if given and "counts_by" in cfg:
            gsource = mapping.source_for(given["field"])
            for row in pool_rows:
                row[source] = ""
            for gvalue, counts in cfg["counts_by"].items():
                group = [r for r in pool_rows if r.get(gsource) == gvalue]
                values = [label for label, n in counts.items() for _ in range(int(n))]
                if len(values) != len(group):
                    print(f"[synthetic] {key} | {gvalue}: declared {len(values)} values "
                          f"for {len(group)} subjects")
                rng.shuffle(values)
                for row, value in zip(group, values):
                    row[source] = value
            continue

        if scope != "subject" and ("per_subject" in cfg or "sequences" in cfg):
            by_record: dict[str, list[dict]] = {}
            for row in pool_rows:
                by_record.setdefault(row[mapping.subject_id.source], []).append(row)
            for events in by_record.values():
                events.sort(key=lambda r: int(r["redcap_repeat_instance"]))

            # `per_subject`: counts are *patients*, not rows -- what the
            # Overview charts report. Each patient gets distinct values, one
            # per event, so "patients who received X" is exact. Greedy
            # assignment (largest demand first, most-remaining value first)
            # always succeeds when the counts came from a real cohort.
            if "per_subject" in cfg:
                remaining = {k: int(n) for k, n in cfg["per_subject"].items()}
                order = sorted(by_record.values(), key=lambda ev: (-len(ev), rng.random()))
                for events in order:
                    picks = sorted((v for v in remaining if remaining[v] > 0),
                                   key=lambda v: (-remaining[v], rng.random()))[:len(events)]
                    if len(picks) < len(events):
                        print(f"[synthetic] {key}: ran out of distinct values")
                    for row, value in zip(events, picks + [""] * len(events)):
                        row[source] = value
                        if value:
                            remaining[value] -= 1
                left = sum(remaining.values())
                if left:
                    print(f"[synthetic] {key}: {left} declared patient-values unassigned")

            # `sequences`: each patient's values in event order, joined with
            # " | " ("-" = blank). Assigned to patients with that many events,
            # so first-value rollups and event-level counts are both exact.
            else:
                by_len: dict[int, list[list[str]]] = {}
                for seq, n in cfg["sequences"].items():
                    values = ["" if v.strip() == "-" else v.strip() for v in seq.split("|")]
                    by_len.setdefault(len(values), []).extend([values] * int(n))
                for events in by_record.values():
                    options = by_len.get(len(events))
                    if not options:
                        print(f"[synthetic] {key}: no declared sequence of length {len(events)}")
                        continue
                    values = options.pop(rng.randrange(len(options)))
                    for row, value in zip(events, values):
                        row[source] = value
                left = sum(len(v) for v in by_len.values())
                if left:
                    print(f"[synthetic] {key}: {left} declared sequences unassigned")
            continue

        if given:
            gsource = mapping.source_for(given["field"])
            subset = [r for r in pool_rows if r.get(gsource) == given["equals"]]
            # The field describes only this subgroup -- a sequencing result
            # belongs to the patients who were sequenced, not to everyone.
            for row in pool_rows:
                if row not in subset:
                    row[source] = ""

        if "counts" in cfg:
            pool: list[str] = []
            for label, n in cfg["counts"].items():
                pool.extend([label] * int(n))
            if len(pool) > len(subset):
                # Published leaf counts can exceed the group when a patient
                # carries two alterations. Say so rather than silently trim.
                print(f"[synthetic] {key}: declared {len(pool)} values for "
                      f"{len(subset)} subjects; truncating {len(pool) - len(subset)}")
            rng.shuffle(pool)
            for row, value in zip(subset, pool):
                row[source] = value
            for row in subset[len(pool):]:
                row[source] = ""

            # A declared-unknown age must stay unknown. The loader would
            # otherwise recompute it from the invented DOB, which is adult.
            rule = mapping.rules_for(scope).get(source)
            if rule is not None and rule.derive == "age":
                fallbacks = [r.source for r in mapping.rules_for(scope).values()
                             if r.derive == "age_fallback"]
                for row in subset:
                    if row.get(source) == "":
                        for fb in fallbacks:
                            row[fb] = ""

        elif "integer_range" in cfg:
            lo, hi = cfg["integer_range"]
            mode = cfg.get("mode", (lo + hi) / 2)
            for row in subset:
                row[source] = str(int(rng.triangular(lo, hi, mode)))


def generate(
    n_subjects: int = 420,
    seed: int = 20260824,
    mapping: ProjectMapping | None = None,
    dictionary: list[dict] | None = None,
) -> list[dict]:
    mapping = mapping or get_mapping()
    raw = dictionary if dictionary is not None else metadata.load_cache()
    if raw is None:
        raise RuntimeError(
            "No cached data dictionary. Run `python -m app.etl.inspect` first, or "
            "pass one in -- synthetic data is generated from the project's own "
            "field definitions."
        )
    meta = metadata.parse(raw)
    declared = mapping.synthetic or {}
    n_subjects = int(declared.get("n_subjects", n_subjects))
    rng = random.Random(int(declared.get("seed", seed)))

    subject_rules = mapping.rules_for("subject")
    rows: list[dict] = []
    sites = list(declared.get("sites") or SITES)

    # `events: {kind: {n_events: n_subjects}}` fixes how many rows of each
    # instrument a patient has -- exact per-patient counts, not 1-3 at random.
    event_pools: dict[str, list[int]] = {}
    for kind, dist in (declared.get("events") or {}).items():
        pool = [int(k) for k, n in dist.items() for _ in range(int(n))]
        if len(pool) != n_subjects:
            print(f"[synthetic] events.{kind}: declared {len(pool)} subjects, "
                  f"generating {n_subjects}")
        rng.shuffle(pool)
        event_pools[kind] = pool

    for i in range(n_subjects):
        site = rng.choice(sites)
        record = f"{site}_{1000 + i}"
        index = date(2008, 1, 1) + timedelta(days=rng.randint(0, 6200))

        row = {
            mapping.subject_id.source: record,
            "redcap_repeat_instrument": "",
            "redcap_repeat_instance": "",
            # identifiers the pipeline must strip -- present on purpose
            "first_name": rng.choice(FIRST),
            "last_name": rng.choice(LAST),
            "mrn_bwh": f"BWH-{rng.randint(10000000, 99999999)}",
            "mrn_dfci": f"DFCI-{rng.randint(1000000, 9999999)}",
            mapping.index_date_from: index.strftime("%Y-%m-%d"),
        }
        for source, rule in subject_rules.items():
            if source in row or source not in meta:
                continue
            if rule.derive == "day_offset":
                row[source] = (index + timedelta(days=rng.randint(30, 3000))).strftime("%Y-%m-%d")
            elif rule.derive == "age_fallback":
                row[source] = (index - timedelta(days=rng.randint(20, 85) * 365)).strftime("%Y-%m-%d")
            elif rule.derive == "age":
                row[source] = str(rng.randint(18, 94))
            else:
                row[source] = _value(meta[source], index, rng)
        rows.append(row)

        # ---- repeating instruments ----
        for kind in mapping.event_kinds():
            label = next(iter(mapping.labels_for(kind)), kind)
            day = rng.randint(0, 60)
            pool = event_pools.get(kind)
            n_events = (pool[i] if pool is not None and i < len(pool)
                        else rng.randint(REPEATS["min"], REPEATS["max"]))
            for n in range(n_events):
                day += rng.randint(*REPEATS["gap"]) if n else 0
                start = index + timedelta(days=day)
                event = {
                    mapping.subject_id.source: record,
                    "redcap_repeat_instrument": label,
                    "redcap_repeat_instance": str(n + 1),
                    # an unflagged accession, so the audit has something to find
                    "surgical_accession": f"S{start.strftime('%y')}-{rng.randint(10000, 99999)}",
                }
                for source, rule in mapping.rules_for(kind).items():
                    if source not in meta:
                        continue
                    if rule.derive == "day_offset":
                        offset = 0 if rule.key == "start_day" else rng.randint(30, 300)
                        event[source] = (start + timedelta(days=offset)).strftime("%Y-%m-%d")
                    else:
                        event[source] = _value(meta[source], index, rng)
                rows.append(event)

    _apply_declared(rows, mapping, rng)
    return rows
