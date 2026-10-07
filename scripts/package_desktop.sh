#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/../apps/desktop"
npm run tauri:build

