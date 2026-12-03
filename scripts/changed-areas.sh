#!/usr/bin/env bash
# 기준 ref 대비 변경된 파일을 검사 영역으로 분류해 공백으로 구분해 출력합니다.
# 사용: scripts/changed-areas.sh <기준 ref>   예: scripts/changed-areas.sh origin/develop
# 영역: backend frontend database monitoring docs ci. 어느 영역에도 속하지 않는 파일은 무시합니다.
set -euo pipefail
BASE="${1:?기준 ref가 필요합니다. 예: origin/develop}"
cd "$(git rev-parse --show-toplevel)"

declare -A seen=()
while IFS= read -r f; do
  case "$f" in
    backend/*) seen[backend]=1 ;;
    frontend/*) seen[frontend]=1 ;;
    database/*) seen[database]=1 ;;
    monitoring/*) seen[monitoring]=1 ;;
    team-docs/*|README.md) seen[docs]=1 ;;
    scripts/lint/*|scripts/checks/frontend*) seen[frontend]=1; seen[ci]=1 ;;
    .github/*|scripts/*) seen[ci]=1 ;;
  esac
done < <(git diff --name-only "$BASE"...HEAD)

out=()
for a in backend frontend database monitoring docs ci; do
  [ -n "${seen[$a]:-}" ] && out+=("$a")
done
echo "${out[*]:-}"
