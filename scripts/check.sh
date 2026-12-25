#!/bin/sh
# Every check a change must pass. Works in the main folder and in any worktree.
# Arguments go to pytest: scripts/check.sh tests/test_ask.py
set -e
cd "$(dirname "$0")/.."
shared=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
PATH="$shared/.venv/bin:$PATH"
ruff check .
ruff format --check .
if command -v npm >/dev/null; then
  node --check src/metriglot/web/app.js
  (cd frontend && { [ -d node_modules ] || npm ci --no-audit --no-fund; } && npm run check && npm run build)
else
  echo "npm not found: frontend not checked"
fi
python -m pytest -q "$@"
