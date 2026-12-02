"""Runs queued and scheduled loads.

This is the only process that needs REDCAP_API_TOKEN. The web API queues a
request; this drains it. Today they run on the same machine, but nothing in
the design requires that -- move this to the host that holds the token and the
portal never touches REDCap at all.

    python -m app.etl.worker --once             # drain the queue and exit
    python -m app.etl.worker --watch            # poll forever (interval below)
    python -m app.etl.worker --schedule         # queue a scheduled run, then drain
"""
from __future__ import annotations

import argparse
import io
import sys
import time
import traceback
from contextlib import redirect_stdout
from datetime import UTC, datetime

from sqlalchemy import select

from app.db import models
from app.db.session import SessionLocal, init_db
from app.etl.load import run as run_load

POLL_SECONDS = 20


def enqueue(source: str = "live", trigger: str = "scheduled",
            requested_by: str | None = None) -> int:
    with SessionLocal() as db:
        job = models.LoadRun(source=source, trigger=trigger, requested_by=requested_by)
        db.add(job)
        db.commit()
        return job.id


def _claim(db) -> models.LoadRun | None:
    """Take the oldest queued run, if any.

    Marking it running before doing the work is what stops two workers, or a
    cron run overlapping an admin click, from pulling REDCap twice at once.
    """
    job = db.scalar(
        select(models.LoadRun)
        .where(models.LoadRun.status == "queued")
        .order_by(models.LoadRun.requested_at)
        .limit(1)
        .with_for_update(nowait=False)
    )
    if job is None:
        return None
    job.status = "running"
    job.started_at = datetime.now(UTC).replace(tzinfo=None)
    db.commit()
    return job


def _finish(db, job, status: str, message: str, loaded=None, removed=None) -> None:
    job.status = status
    job.finished_at = datetime.now(UTC).replace(tzinfo=None)
    job.message = message[-4000:]
    job.subjects_loaded = loaded
    job.subjects_removed = removed
    db.commit()


def drain(limit: int = 10) -> int:
    """Run every queued job. Returns how many ran."""
    init_db()
    ran = 0
    for _ in range(limit):
        with SessionLocal() as db:
            job = _claim(db)
            if job is None:
                return ran
            job_id, source = job.id, job.source

        buffer = io.StringIO()
        try:
            # The loader reports through stdout; capture it as the run log so
            # an admin sees exactly what a scheduled run did.
            with redirect_stdout(buffer):
                code = run_load(source, reset=False)
            output = buffer.getvalue()
            loaded = _parse_int(output, "[load] wrote ")
            removed = _parse_int(output, "[load] removed ")
            status = "success" if code == 0 else "failed"
            message = output if code == 0 else output + "\n(loader exited non-zero)"
        except Exception:
            status, message = "failed", buffer.getvalue() + "\n" + traceback.format_exc()
            loaded = removed = None

        with SessionLocal() as db:
            job = db.get(models.LoadRun, job_id)
            _finish(db, job, status, message, loaded, removed)
        print(f"[worker] run {job_id} ({source}) -> {status}")
        ran += 1
    return ran


def _parse_int(text: str, prefix: str) -> int | None:
    for line in text.splitlines():
        if line.startswith(prefix):
            token = line[len(prefix):].split()[0]
            if token.isdigit():
                return int(token)
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--once", action="store_true", help="drain the queue and exit")
    parser.add_argument("--watch", action="store_true", help="poll continuously")
    parser.add_argument("--schedule", action="store_true",
                        help="queue a scheduled run, then drain (for cron)")
    parser.add_argument("--source", default="live", choices=["live", "synthetic"])
    args = parser.parse_args()

    init_db()

    if args.schedule:
        job_id = enqueue(source=args.source, trigger="scheduled")
        print(f"[worker] queued scheduled run {job_id}")
        return 0 if drain() else 1

    if args.watch:
        print(f"[worker] polling every {POLL_SECONDS}s; Ctrl-C to stop")
        while True:
            try:
                drain()
            except Exception:
                traceback.print_exc()
            time.sleep(POLL_SECONDS)

    drain()
    return 0


if __name__ == "__main__":
    sys.exit(main())
