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
(cd backend && python3 -m compileall -q src tests generate.py) || rc=1
(cd backend && python3 -m unittest discover -s tests -v) || rc=1
if command -v node >/dev/null; then
  (cd backend && node tests/test_ui.js) || rc=1
  (cd backend && node tests/test_access_ui.js) || rc=1
else
  echo "UNVERIFIED: node 도구 없음"
  missing=3
fi
if (( rc != 0 )); then
  exit "$rc"
fi
exit "$missing"
