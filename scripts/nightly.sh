#!/usr/bin/env bash
# Daily refresh from REDCap. Point cron or launchd at this.
#
# Deliberately does NOT pass --reset: a pure upsert means a failure part-way
# leaves yesterday's data intact rather than emptying the portal. Subjects that
# have disappeared from REDCap are removed by the loader's own delete pass,
# which refuses to run if the export looks partial.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/backend"
mkdir -p "$ROOT/data/logs"
LOG="$ROOT/data/logs/load-$(date +%Y%m%d-%H%M%S).log"

{
  echo "=== $(date -Iseconds) scheduled refresh ==="
  "$ROOT/.venv/bin/python" -m app.etl.inspect --cached || true
  "$ROOT/.venv/bin/python" -m app.etl.worker --schedule --source live
} >>"$LOG" 2>&1

status=$?
if [ $status -ne 0 ]; then
  echo "10-417 portal: nightly load FAILED — see $LOG" >&2
  # cron mails stderr to the crontab owner; replace with your own alerting.
  exit $status
fi

# keep a month of logs
find "$ROOT/data/logs" -name 'load-*.log' -mtime +30 -delete 2>/dev/null || true
echo "ok — $LOG"
