#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/../apps/backend"
.venv/bin/python run_local.py
