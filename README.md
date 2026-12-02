# 10-417 Portal

A query interface onto a de-identified copy of the neuro-oncology tissue bank
REDCap, for researchers outside the institution.

Outside collaborators get a cohort builder and a REST API over patient,
pathology, and treatment data. They do not get PHI, and they do not get an
account on any system that holds PHI — the portal reads a separate database
that identifiers were never loaded into.

**The de-identification contract is [docs/DEIDENTIFICATION.md](docs/DEIDENTIFICATION.md).**
Read that before pointing this at live data.

---

## What's here

```
backend/app/
  etl/          REDCap -> de-identified snapshot (the only thing that sees PHI)
  services/     query engine, aggregation, Kaplan-Meier
  api/          REST routes, auth, audit log
  db/           portal schema
frontend/src/
  pages/        Explore, Cohorts, Account, Admin
  components/   filter rail, charts, subject drawer
docs/           the de-identification contract
```

## Running it

Needs Python 3.13 and Node 25 (the versions it is tested with). Commands
below are **Windows PowerShell**. On macOS/Linux, substitute
`.venv/bin/python` for `.venv\Scripts\python.exe`, `/` for `\`, `&&` for
`;`, and the `.sh` script for each `.ps1`.

If PowerShell refuses to run the scripts ("running scripts is disabled"),
either allow your own scripts once:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

or prefix each one with `powershell -ExecutionPolicy Bypass -File`.

**1. Install**

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r backend\requirements.lock
cd frontend; npm ci; cd ..
```

`requirements.lock` pins the exact versions the portal was tested with and
works on both Windows and macOS. `requirements.txt` holds the loose ranges it
was generated from.

**2. Configure**

```powershell
Copy-Item .env.example .env
.\.venv\Scripts\python -c "import secrets; print(secrets.token_hex(32))"   # -> SESSION_SECRET
```

Leave `REDCAP_API_TOKEN` empty for now. `.env` is gitignored; keep it that way.

**3. Load data**

Synthetic data, so nothing touches REDCap:

```powershell
cd backend; ..\.venv\Scripts\python -m app.etl.load --synthetic; cd ..
```

Add `--reset` to start the research tables from scratch. **Use that rather than
deleting `data/portal.db`** — accounts, API keys, saved cohorts, and the query
log live in the same file, and `--reset` leaves them alone:

```powershell
cd backend; ..\.venv\Scripts\python -m app.etl.load --synthetic --reset; cd ..
```

420 invented subjects with realistic disease and survival distributions. The
generator emits fake names, MRNs, and accessions on purpose, so the
de-identification path is genuinely exercised and the post-load audit has
something to catch if it ever regresses.

**4. Start**

```powershell
.\scripts\dev.ps1
```

(macOS: `./scripts/dev.sh`.) API on `:8010` (docs at `/docs`), portal on `:5180`.

**The first account to register becomes the administrator and is auto-approved.**
Every account after that lands in a queue under Admin → Access requests.

## Going live against REDCap

1. Put a real token in `.env`. Use one scoped to export only.
2. **Reconcile the field map against the real data dictionary first.** This
   fetches metadata only — no patient data — and tells you where the map is
   wrong before anything moves:
   ```powershell
   cd backend; ..\.venv\Scripts\python -m app.etl.inspect
   ```
   It reports fields REDCap flags as identifiers, fields our map references
   that don't exist, and fields in the project we're leaving behind. Fix
   anything it calls FATAL; a live load refuses to run otherwise.
3. Dry run — transforms and audits without writing:
   ```powershell
   ..\.venv\Scripts\python -m app.etl.load --live --dry-run
   ```
4. Load. Non-zero exit means the identifier audit found something, and the
   database should not be exposed until it's fixed:
   ```powershell
   ..\.venv\Scripts\python -m app.etl.load --live
   ```
5. Schedule it. The load is idempotent — subjects are matched on their
   `subject_id` (the REDCap record number), so re-running updates in place.
   On Windows, `scripts\register-nightly-task.ps1` installs a daily Task
   Scheduler job; see [docs/SCHEDULING.md](docs/SCHEDULING.md).

Field names in `app/etl/field_map.py` were read off existing analysis
notebooks, so step 2 is not optional on the first run. Anything unmapped is
simply not loaded, which fails safe — but you should know *what* you're
leaving behind rather than discovering it later.

Every live load also strips whatever REDCap's data dictionary flags as an
identifier, before the transform sees the row. That gate is independent of the
field map, so a PHI field added to the project after this code was written is
blocked without anyone editing anything.

## Patient reports

Clicking a subject opens a full report in a side panel, so the cohort stays on
screen: clinical summary grouped as the mapping groups it, a per-patient
swimmer plot on a day-zero axis, and one table per instrument.

**Export PDF** uses the browser's own print pipeline rather than a PDF library.
The plot stays vector, the text stays selectable, and it costs no dependencies.
Printing hides the interface and expands the panel to the page — one component
serves both the screen and the paper, so they cannot drift apart.

Event tables show only columns this patient actually has a value for. The
specimen instrument declares seventeen fields; showing them all would be a wall
of em dashes across two pages.

## Editing the mapping

`config/project.yml` is read once at startup and cached. **After changing it,
restart the API** — otherwise the query registry serves the previous version and
newly-declared fields come back as `Unknown field`. The loader picks up changes
on every run, so only the web process needs restarting.

```powershell
..\.venv\Scripts\python -m app.etl.inspect   # reconcile the edit against the dictionary
# restart uvicorn, then reload if field mappings changed
```

## The API

Same query language as the UI. Every cohort in the portal shows its own
request under **Use the API** — build by clicking, then copy the curl, Python,
or R equivalent.

```bash
curl -X POST http://localhost:8010/api/v1/subjects/query \
  -H "Authorization: Bearer $COHORT_PORTAL_KEY" \
  -H "Content-Type: application/json" \
  -d '{"filters":[{"field":"idh_status","op":"in","value":["IDH Wildtype"]},
                  {"field":"has_wsi","op":"eq","value":true}],"logic":"AND"}'
```

| Endpoint | Purpose |
|---|---|
| `GET /meta/fields` | every queryable field, its type, and its observed values |
| `POST /cohort/count` | how many subjects match |
| `POST /subjects/query` | matching subjects, paginated |
| `GET /subjects/{id}` | one subject with specimens, treatment, radiation |
| `POST /subjects/timeline` | day-zero aligned courses |
| `POST /aggregate` | counts grouped by a field, with cell suppression |
| `POST /histogram` | distribution of a numeric field |
| `POST /survival` | Kaplan-Meier, optionally stratified, with a log-rank test |
| `POST /export/csv` | the cohort as CSV |

Operators: `in`, `not_in`, `eq`, `ne`, `gt`, `gte`, `lt`, `lte`, `between`,
`is_null`, `not_null`, `contains`.

A filter on a specimen or treatment field selects the *subject* who has a
matching row, so `tumor_status = Recurrent AND agent = Lomustine` finds
patients who had both — not necessarily on the same row.

## Access

Keys are issued per user under Account and sent as `Authorization: Bearer`.
Only the SHA-256 is stored; the key itself is shown once. Passwords use
scrypt. Every query is written to `query_log` against the key that made it,
readable under Admin.

## Deliberate omissions

- **No slide images.** The portal reports whether a subject has a whole-slide
  image or sequencing, and nothing more. SlideCap holds PHI, so linking the
  two is a separate decision with its own review.
- **No write path.** The portal cannot modify REDCap. The ETL is export-only.

## Moving between machines

The code travels through GitHub; nothing else does.

- **`.env`** is gitignored. Copy `.env.example` and type the values in on each
  machine. Prefer a separate REDCap token per machine, so either can be
  revoked alone.
- **`data/`** is gitignored as a whole. `data/portal.db` holds the research
  tables *and* the accounts, API-key hashes, saved cohorts and query log.
  Either copy it once over a secure channel (users keep their accounts and
  keys), or rebuild with `app.etl.load --live` (everyone re-registers; the
  first account becomes admin). Regenerate the dictionary cache with
  `app.etl.inspect`.
- **Only one machine serves the portal and runs the nightly load.** Two
  databases fed separately drift apart.
- After `git pull`: re-run `pip install -r backend\requirements.lock` if the
  lock changed, `npm ci` if `package-lock.json` changed, and restart the API
  if `config/*.yml` changed.

Line endings are fixed by `.gitattributes` (`.sh` stays LF, `.ps1` CRLF), so
the scripts work whichever machine checked them out.
