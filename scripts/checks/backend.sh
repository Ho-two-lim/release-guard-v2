#!/usr/bin/env bash
set -uo pipefail
rc=0
missing=0
ruff=ruff
if [[ "${GITHUB_ACTIONS:-}" == true ]]; then
  ruff="$RUNNER_TEMP/release-guard-bin/ruff"
fi
if command -v "$ruff" >/dev/null; then
  "$ruff" --version || rc=1
  "$ruff" check backend || rc=1
  "$ruff" format --check backend || rc=1
else
  echo "UNVERIFIED: ruff 도구 없음"
  missing=3
fi
if python3 -I -c 'import pytest' 2>/dev/null; then
  python3 -m pytest backend || rc=1
else
  echo "UNVERIFIED: pytest 도구 없음"
  missing=3
fi
if (( rc != 0 )); then
  exit "$rc"
fi
exit "$missing"
