#!/usr/bin/env bash
# The PLGA demo instance.
#
# Separate mapping, separate database, separate ports -- it cannot touch the
# main portal's data or processes. Built entirely from the data dictionary and
# published aggregate figures; no REDCap record is ever read.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

export PROJECT_MAPPING="$ROOT/config/plga.yml"
export DATABASE_URL="sqlite:///./data/plga.db"
export APP_NAME="PLGA Portal"
export CORS_ORIGINS="http://localhost:5190"
# No token: this instance has no business talking to REDCap.
export REDCAP_API_TOKEN=""

# Small-cell suppression is OFF here, deliberately. The figures in this demo
# are synthetic reproductions of already-published aggregates, so there is no
# one to re-identify, and the talk needs the small categories (NTRK n=3,
# KRAS n=3) visible.
#
# To demonstrate the privacy behaviour instead, set this to 5 and the portal
# will hide those groups and say why.
export MIN_CELL_SIZE=1

if [ ! -f data/plga.db ]; then
  echo "Building the PLGA demo database from the data dictionary..."
  (cd backend && "$ROOT/.venv/bin/python" -m app.etl.load --synthetic)
fi

cleanup() { kill 0 2>/dev/null || true; }
trap cleanup EXIT INT TERM

(cd backend && exec "$ROOT/.venv/bin/python" -m uvicorn app.main:app --port 8020) &
# vite.config.ts reads these; without PORTAL_API_PORT the client would proxy
# to the main portal's API on 8010 and show 10-417 data under a PLGA banner.
(cd frontend && PORTAL_API_PORT=8020 PORTAL_WEB_PORT=5190 exec npx vite) &

echo
echo "  PLGA demo   http://localhost:5190"
echo "  API         http://localhost:8020/docs"
echo "  (main portal is untouched on 5180 / 8010)"
echo
wait
