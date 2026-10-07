#!/usr/bin/env bash
set -e
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR/apps/backend"
.venv/bin/python run_local.py &
BACKEND_PID=$!
cd "$ROOT_DIR/apps/desktop"
npm run dev
kill "$BACKEND_PID"
