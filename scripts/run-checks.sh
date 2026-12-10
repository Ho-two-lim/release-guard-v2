#!/usr/bin/env bash
# 이름 규칙과 변경 영역별 검사를 실행하고 결과를 한 줄로 모읍니다. 검사 결과가 FAIL이어도 종료 코드는 0이며,
# 판정은 scripts/ci-gate.py가 합니다.
# 사용: scripts/run-checks.sh "<영역 목록>"
# 환경 변수: BRANCH(이름 검사 시 필수), PR_TITLE과 BASE_REF(PR일 때), SKIP_NAMING=1(이름 검사 생략, 통합 CI),
#            GITHUB_OUTPUT(CI일 때 statuses를 기록)
set -uo pipefail
cd "$(git rev-parse --show-toplevel)" || exit 1
AREAS="${1:-}"
statuses=()

if [ "${SKIP_NAMING:-0}" != 1 ]; then
  echo "::group::naming"
  if python3 -I scripts/check-naming.py --branch "${BRANCH:?BRANCH가 필요합니다}" --title "${PR_TITLE:-}" --base "${BASE_REF:-}"; then
    statuses+=("naming=PASS")
  else
    statuses+=("naming=FAIL")
  fi
  echo "::endgroup::"
fi

for area in $AREAS; do
  echo "::group::$area"
  out="$(bash scripts/check.sh "$area" 2>&1)"; rc=$?
  echo "$out"
  st="$(echo "$out" | grep '^STATUS=' | tail -n1 | cut -d= -f2)"
  [ -n "$st" ] || st=FAIL
  [ $rc -eq 2 ] && st=FAIL
  statuses+=("$area=$st")
  echo "::endgroup::"
done

joined="${statuses[*]}"
echo "검사 결과: $joined"
[ -z "${GITHUB_OUTPUT:-}" ] || echo "statuses=$joined" >> "$GITHUB_OUTPUT"
exit 0
