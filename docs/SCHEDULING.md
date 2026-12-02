# Scheduled and on-demand loads

## Two ways a load happens

**Scheduled** — `scripts/nightly.ps1` (Windows) or `scripts/nightly.sh`
(macOS/Linux) queues a run and drains it.
**On demand** — an admin clicks *Refresh from REDCap* in the portal.

Both go through the same queue and land in the same `load_runs` history, so
there is one place to see what happened and why.

## Why a queue instead of the API just doing it

The web process holds no REDCap token. That is the whole basis of the PHI
boundary: a bug in the query layer cannot reach REDCap because there is no
code path and no credential.

An admin clicking *Refresh* therefore does not pull anything. It writes a row
to `load_runs` with status `queued`. The **worker** — the only process that
reads `REDCAP_API_TOKEN` — claims it, runs the load, and records the result.

Today both run on your machine. Nothing requires that: move the worker to the
host that holds the token and the portal never touches REDCap at all. The
queue is a table, so they only need to share a database.

## Installing the daily job

**Not installed by default, deliberately.** A laptop sleeps, and the token
would then live on the same machine as the published portal. Install this on
whatever host ends up running the deployment.

Windows (Task Scheduler), daily at 02:30. From an elevated PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\register-nightly-task.ps1
```

It registers `scripts\nightly.ps1` to run whether or not you are logged on
(S4U logon, so no password is stored). Pass `-At 03:15` for another time, or
`-Unregister` to remove it. Test it straight away rather than waiting a night:

```powershell
Start-ScheduledTask -TaskName '10-417 Portal nightly load'
Get-ScheduledTaskInfo -TaskName '10-417 Portal nightly load'   # LastTaskResult 0 = ok
```

launchd (macOS), daily at 02:30. Edit the two paths in the plist to match
your checkout first:

```bash
cp scripts/com.10417.portal.load.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.10417.portal.load.plist
```

cron (Linux):

```
30 2 * * *  /path/to/CohortPortal/scripts/nightly.sh
```

**Install it on one machine only.** If the portal moves, unload the job on
the old machine (`launchctl unload ...` / `register-nightly-task.ps1
-Unregister`) before installing it on the new one.

Or run the worker as a daemon and let it poll, if you would rather have
on-demand refreshes picked up within seconds rather than at the next cron tick:

```bash
python -m app.etl.worker --watch
```

## What the nightly script does, and does not, do

* Runs `inspect --cached` first, so a mapping that has drifted from the
  dictionary is visible in the log.
* Loads **without `--reset`**. A pure upsert means a failure part-way through
  leaves yesterday's data intact rather than emptying the portal.
* Removes subjects that have disappeared from REDCap — a withdrawal has to
  propagate, not linger.
* **Refuses to delete** if the export accounts for less than 90% of the
  subjects already loaded (`MIN_RETAINED_FRACTION` in `load.py`). A sudden
  drop is far more likely to be a partial export than a mass withdrawal, and
  that deletion would be unrecoverable.
* Writes a timestamped log to `data/logs/` and keeps 30 days.
* Exits non-zero on failure. **On Windows that only shows as Task
  Scheduler's "Last Run Result"; cron mails stderr to the crontab owner.
  Neither is read unprompted -- wire the failure branch of the script to real
  alerting (email, a Teams webhook) on an unattended machine.** A scheduled job that fails silently is worse than none.

## Freshness

`/meta/summary` reports `data_as_of` from the last **successful** run, not
from row timestamps. Those differ whenever a refresh finds nothing new, and
"as of yesterday" after a clean sync today would be misleading. The portal
shows it under the subject count.

## Concurrency

The worker marks a run `running` before starting, and the API refuses to queue
a second while one is `queued` or `running`. A cron tick overlapping an admin
click will not pull REDCap twice.
