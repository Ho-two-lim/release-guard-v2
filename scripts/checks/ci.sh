#!/usr/bin/env bash
set -uo pipefail
rc=0
missing=0
[[ -f .github/workflows/ci.yml ]] || { echo "ci.yml이 없습니다."; rc=1; }
mapfile -d '' -t shell_files < <(find scripts -path scripts/lint -prune -o -name '*.sh' -type f -print0)
mapfile -d '' -t python_files < <(find scripts -path scripts/lint -prune -o -name '*.py' -type f -print0)
mapfile -d '' -t dockerfiles < <(
  { git ls-files -z 'Dockerfile' '*/Dockerfile' '*/Dockerfile.*'; find scripts/release/fixtures -name Dockerfile -type f -print0; } |
    sort -zu
)

for f in "${shell_files[@]}"; do
  bash -n "$f" || rc=1
done
python3 -I - "${python_files[@]}" <<'PY' || rc=1
import ast
from pathlib import Path
import sys

for file in sys.argv[1:]:
    ast.parse(Path(file).read_text(encoding="utf-8"), filename=file)
PY

run_tool() {
  if [[ "${GITHUB_ACTIONS:-}" == true ]]; then
    local tool="$1"
    shift
    set -- "$RUNNER_TEMP/release-guard-bin/$tool" "$@"
  fi
  if command -v "$1" >/dev/null; then
    local version
    if ! version="$("$1" --version)"; then
      rc=1
      return
    fi
    printf '%s\n' "$version"
    if [[ "${1##*/}" == shellcheck ]] && ! grep -qx 'version: 0\.10\.0' <<< "$version"; then
      echo "UNVERIFIED: ShellCheck 0.10.0이 필요합니다."
      missing=3
      return
    fi
    "$@" || rc=1
  else
    echo "UNVERIFIED: $1 도구 없음"
    missing=3
  fi
}

run_tool shellcheck -S warning -x "${shell_files[@]}"
if [[ "$missing" == 0 ]]; then
  SHELLCHECK_OPTS='-S warning' run_tool actionlint
else
  # 예상 버전이 없는 경우에도 workflow 스키마는 검사합니다.
  run_tool actionlint -shellcheck=''
fi
python3 -I scripts/checks/workflow-pins.py || rc=1
if (( ${#dockerfiles[@]} > 0 )); then
  run_tool hadolint "${dockerfiles[@]}"
fi
python3 -I scripts/release/test-detect.py || rc=1
update_status=0
python3 -I scripts/release/test-update-gitops.py || update_status=$?
case "$update_status" in
  0) ;;
  3) missing=3 ;;
  *) rc=1 ;;
esac
if (( rc != 0 )); then
  exit "$rc"
fi
exit "$missing"
