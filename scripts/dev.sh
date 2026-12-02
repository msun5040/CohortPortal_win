#!/usr/bin/env bash
# Start the API and the portal together. Ctrl-C stops both.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ ! -x .venv/bin/python ]; then
  echo "No virtualenv. Run: python3 -m venv .venv && ./.venv/bin/pip install -r backend/requirements.txt"
  exit 1
fi

if [ ! -f data/portal.db ]; then
  echo "No portal database yet — loading synthetic data."
  (cd backend && "$ROOT/.venv/bin/python" -m app.etl.load --synthetic)
fi

cleanup() { kill 0 2>/dev/null || true; }
trap cleanup EXIT INT TERM

(cd backend && exec "$ROOT/.venv/bin/python" -m uvicorn app.main:app --reload --port 8010) &
(cd frontend && exec npm run dev) &

echo
echo "  API     http://localhost:8010/docs"
echo "  Portal  http://localhost:5180"
echo
wait
