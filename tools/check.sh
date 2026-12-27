#!/usr/bin/env bash
# Runs the same checks locally and in CI: the tests of Klarflux, then the shared
# quality gate (tools/gate.sh). The secret scan (gitleaks), the personal data
# scan, CodeQL and the Apps Script tests are separate steps in CI.
#
# Usage: tools/check.sh [revision-range]
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== Tests (pytest)"
uv run --locked pytest --cov --cov-report=xml

tools/gate.sh "$@"
