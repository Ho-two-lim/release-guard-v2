#!/usr/bin/env bash
set -euo pipefail
mapfile -d '' -t files < <(git ls-files -z 'monitoring/*.yaml' 'monitoring/*.yml')
if (( ${#files[@]} == 0 )); then
  exit 4
fi
if ! command -v yamllint >/dev/null; then
  echo "UNVERIFIED: yamllint 도구 없음"
  exit 3
fi
yamllint "${files[@]}"
