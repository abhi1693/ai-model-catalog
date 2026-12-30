#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
(cd backend && uv run --locked --no-build python export_openapi.py --check)
npm --prefix frontend run generate -- --outdated
npm --prefix frontend run typecheck
