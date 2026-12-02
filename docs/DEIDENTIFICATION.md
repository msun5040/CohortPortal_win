# De-identification contract

This document is the field-level record of what leaves REDCap and what does
not. It is written to be read by a data governance or IRB reviewer, and it
is kept in step with the code by three things:

| Artifact | Role |
|---|---|
| `backend/app/etl/metadata.py` | reads REDCap's own `identifier` flag and blocks those fields before anything else runs |
| `backend/app/etl/field_map.py` | the machine-readable version of the tables below |
| `backend/app/etl/deident.py` | the transform, which reads only from that map |
| `backend/app/etl/verify.py` | a scan of the loaded database that fails the load if an identifier pattern survives |

## Where the boundary sits

REDCap holds PHI. The portal database does not. They are separate stores, and
the only thing that crosses between them is a scheduled, one-way ETL:

```
REDCap (PHI)  --export-->  deident.transform  --load-->  portal.db  <--query--  researchers
     ^                                                       |
     |                                                       v
 token lives only in the ETL environment                verify.audit
```

The running web API has no REDCap token and no code path that would use one.
A mistake in the query layer therefore cannot expose an identifier, because
the identifier was never loaded. That is the reason for the snapshot design
rather than a live proxy: a live proxy makes the field allowlist the *only*
thing standing between a bug and a disclosure.

## 1. Dropped — never written to the portal

Removed during transform. `verify.audit()` refuses the load if a column is
named after one of these, or if any stored value matches its pattern.

| REDCap field | Why |
|---|---|
| `first_name`, `last_name` | name |
| `dob` | date of birth — survives only as a capped age |
| `mrn_bwh`, `mrn_dfci`, `mrn_df_summaryci` | medical record numbers |
| `surgical_accession`, `op_accesion`, `op_acc` | pathology accessions; these re-link to the slide archive |
| `smid_wgs_t`, `smid` | Broad specimen ids; these re-link to external sequencing |
| `drugs_protocol_num`, `protocol` | protocol numbers — a small trial identifies its participants |
| `brainspec` | internal biobank specimen id |

## 2. Derived — survives only as a transformed value

| REDCap field | Becomes | Rule |
|---|---|---|
| `first_date_of_diagnosis` (or `dodx_mri`) | `diagnosis_year` + day 0 | year retained; the full date anchors every offset and is then discarded |
| `date_last_contact` | `survival_days`, `survival_event` | integer days from diagnosis; event flag separates death from censoring |
| `procedure_date` | `specimens.day_offset` | integer days from diagnosis |
| `drugs_startdt_drug` / `drugs_enddt_drug` | `treatments.start_day` / `end_day` | integer days from diagnosis |
| `rtx_startdate` / `rtx_enddate` | `radiation.start_day` / `end_day` | integer days from diagnosis |
| `age_dx_pathology` (or `dob`) | `age_at_diagnosis`, `age_group` | capped at 89; anyone older is reported as 90 and bucketed `90+` |
| `wsi`, `digital_inclusion` | `has_wsi` | boolean availability flag only |
| `wgs` | `has_wgs` | boolean availability flag only |
| `tissue_dist`, `op` | `has_tissue` | boolean; the destination list is not published |
| `drugs_ct_yn` | `on_clinical_trial` | boolean; the trial is not named |

### Dates

No calendar date of any precision finer than a year is stored. Every event is
an integer count of days from that subject's own first diagnosis. This is the
same convention the GDC uses (`days_to_death`, `days_to_last_follow_up`), and
it has a useful side effect: because every subject's day 0 is their own
diagnosis, courses from different patients are directly comparable on one
axis. The Courses view in the portal is built on exactly that.

### Subject identifiers

`subject_id` **is the REDCap record number, prefixed with the protocol number**
— `10-417-1001`, not a bare `1001`, so an id is self-describing once it leaves
the portal. The prefix comes from `STUDY_PREFIX` and is applied idempotently:
if REDCap record ids already carry the protocol, they pass through unchanged.

The record id is a **study number the investigators assign themselves** — not an
MRN, and not drawn from any hospital system.

Safe Harbor permits the covered entity to attach a re-identification code,
provided the code is not derived from any attribute of the individual and the
crosswalk is not disclosed. An investigator-assigned study number satisfies the
first condition, and there is no crosswalk to disclose here because the code
*is* the record id. This is the same convention dbGaP accessions and TCGA
barcodes follow.

The decision, and the condition it rests on, is recorded in code at
`field_map.PUBLISHED_IDENTIFIERS`:

> the record id is a study number the investigators assign themselves. It is not
> an MRN and not drawn from any hospital system.
> **PRECONDITION:** the assignment scheme must stay arbitrary. Sequential or
> otherwise meaningless numbers are fine; a scheme that encodes anything about
> the patient — initials, birth year, site-plus-date — would be derived from
> patient information and would void this entry.

**The precondition is checked, not just asserted.** `verify.audit()` scans
`subjects.subject_id` along with every other text column, so a record id shaped
like an MRN, an accession, a date, or an SSN fails the load rather than
publishing quietly. That is a regression guard rather than a live concern —
the study team assigns these numbers — but it costs nothing and it means the
decision cannot rot silently if the project's conventions change. There is a
test for it (`test_an_mrn_shaped_record_id_would_trip_the_audit`).

Because the record number is public, there is no separate internal handle: it
doubles as the ETL's upsert key and as the re-link handle for anyone who has
REDCap access. Specimen ids follow it — `10-417-1001-S1`, `10-417-1001-S2`.

*Earlier revisions hashed the record number with a keyed HMAC and kept the
digest in a `source_key` column. That machinery, and the `DEIDENT_SALT` it
needed, were removed once the site determined the record number was safe to
publish — it protected nothing and added a key to manage.*

## 3. Passed through — controlled clinical values

Categorical fields that carry no identifier on their own: sex, race,
ethnicity, institution, vital status, patient- and specimen-level diagnosis,
WHO grade, IDH and MGMT status, molecular driver, surgery type, tumor status,
extent of resection, procedure site, systemic agent and agent class,
discontinuation reason, radiation dose, fractions, site, and modality.

The residual risk in these fields is not any single value but a rare
*combination* of them. That is handled at query time, not here.

## 4. Disclosure control at query time

Aggregate endpoints do not report a bucket with fewer than `MIN_CELL_SIZE`
subjects (default 5).

Suppression alone is not enough. If exactly one bucket is hidden, its count is
recoverable by subtracting the visible buckets from the total, so the next
smallest bucket is hidden alongside it — **complementary suppression**. Row-level
endpoints (`/subjects/query`, `/export/csv`) are not aggregate views and are not
suppressed; they are instead gated by the account and key requirement, and every
call is written to `query_log`.

This mitigates casual differencing. It is not a defense against a determined
adversary running many overlapping queries; that is what the audit log and
revocable per-user keys are for.

## 5. What the three gates actually are

1. **Source-declared.** REDCap's data dictionary carries an `identifier` flag
   per field. Every flagged field is stripped from the export before the
   transform runs, so the field map gets no say in it. See §6.
2. **Load time.** PHI is never written. Enforced by `deident.py` reading from
   `field_map.py`, and checked by `verify.audit()` after every load.
3. **Query time.** Only fields in `query_engine.FIELDS` are addressable. Adding
   a column to the schema does not make it queryable, and an unrecognized
   field name is rejected before it can reach SQL.

Gates 1 and 2 both act at load time but answer to different authorities: gate 1
is what the project owner declared, gate 2 is what we documented. They are
additive, and each covers the other's blind spot.

## 6. The identifier gate

REDCap's metadata export (`content=metadata`) returns, for every field, an
`identifier` column that is `y` when the "Identifier?" box is ticked in the
designer. That annotation is authoritative in a way this document cannot be:
it is maintained by whoever builds the project, and it covers fields added
after this code was written.

Before any record is exported, the loader fetches the dictionary and computes:

```
blocked = {every field where identifier == "y"} - CONSUMED_IDENTIFIERS
```

Blocked fields are removed from every exported row before the transform sees
them. A field the project has declared to be an identifier therefore cannot
reach the portal even if `field_map.py` is wrong about it.

### The two exemptions

Two categories of flagged field are exempt from the gate, for different
reasons. Keeping them separate matters, because they make different claims.

**Consumed then discarded** — `field_map.CONSUMED_IDENTIFIERS`:

| Field | Consumed by | Becomes | Stored |
|---|---|---|---|
| `dob` | age fallback when `age_dx_pathology` is blank | age capped at 89 | no |

**Published by decision** — `field_map.PUBLISHED_IDENTIFIERS`:

| Field | Published as | Basis |
|---|---|---|
| `record_num` | `subject_id` | site decision; see *Subject identifiers* above |

Adding to either set widens what the portal exposes, so each entry has to
state what it becomes and why. A test asserts the two sets stay disjoint.

### Why the flag does not replace the DROP list

The identifier checkbox is a manual annotation, and projects routinely
under-flag. Pathology accessions in particular are usually left unticked even
though they re-link a subject to the slide archive. So the two mechanisms are
additive, never substitutes — there is a test asserting exactly this, using a
dictionary where `surgical_accession` is unflagged and only `DROP` catches it.

### Dates get a second check

Fields whose REDCap validation type begins `date` or `datetime` are checked
separately, because a date finer than a year is a Safe Harbor identifier
whether or not anyone ticked the box. If the field map ever passes a
date-validated field straight through, the load **refuses to run**.

### Reconciling before the first load

```bash
python -m app.etl.inspect          # fetch the dictionary, report, cache it
python -m app.etl.inspect --cached # re-report offline
```

The report answers three questions:

* **Fatal** — does the map pass through anything REDCap calls an identifier or
  a date? A live load will not proceed until this is empty.
* **Flagged but not dropped** — identifiers REDCap knows about that this
  document does not. They are already blocked; adding them to `DROP` makes the
  contract complete.
* **Present but unmapped** — what the project holds that we silently leave
  behind. This is the list worth human review.

It also reports fields our map references that REDCap has never heard of —
those columns would load as null, which is how a renamed field would otherwise
fail silently.

The dictionary contains no patient data — field names, labels, types,
validation, and choice lists only — so it is safe to fetch and review before
any record export. It is cached to `data/redcap_dictionary.json`.

## 7. Verifying a load

```bash
python -m app.etl.inspect                 # reconcile the map against the dictionary
python -m app.etl.load --live --dry-run   # transform and audit, write nothing
python -m app.etl.load --live             # load; exits non-zero if the audit fails
```

The audit also runs on demand from the portal under **Admin → Identifier scan**.

It looks for: calendar dates in any format, MRN-shaped tokens, pathology
accessions, Broad specimen ids, SSNs, email addresses, columns named after a
dropped field, and ages above the cap. Nothing is exempt from the scan —
including `subject_id`, which is how the record-number decision stays honest. A finding means the portal database is
not safe to expose — fix the transform and reload rather than editing the
database.

## 8. Known limitations

* **Free-text.** `dx_path` and `patient_level_dx` are dropdowns in this REDCap
  project, so they are passed through. If either is ever switched to free
  text, it must move to the derived list — free text is where identifiers
  hide. `app.etl.inspect` reports each field's REDCap type, so a switch from
  dropdown to free text is visible; the load will not catch it automatically
  unless the field is also flagged as an identifier.
* **Rare diagnoses.** A subject with a very rare tumor type and a specific
  diagnosis year may be narrow enough to identify with outside knowledge.
  Cell-size suppression covers the aggregate views; the row-level views rely
  on the account gate.
* **Safe Harbor, not Expert Determination.** This implements the Safe Harbor
  identifier list. It has not been through a formal statistical determination
  of re-identification risk.
* **Published record numbers reveal enrollment order.** Sequential ids let a
  recipient infer roughly when a subject was entered, which marginally narrows
  them in combination with a diagnosis year. Accepted as part of the site
  decision to publish the record number; hashing was the alternative and was
  judged not worth the key management.
