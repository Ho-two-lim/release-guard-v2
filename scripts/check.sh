#!/usr/bin/env bash
# 영역별 검사. 로컬과 CI가 같은 스크립트를 사용합니다.
# 사용: scripts/check.sh <backend|frontend|database|monitoring|docs|ci|integration>
# 마지막 줄에 STATUS=<PASS|FAIL|UNVERIFIED|SKIPPED>를 출력합니다.
# 종료 코드: PASS, SKIPPED는 0 / FAIL은 1 / UNVERIFIED는 3 / 사용 오류는 2
#
# 컴포넌트 검사 연결: scripts/checks/<영역>.sh 파일을 추가하면 해당 영역 검사로 실행됩니다.
#   검사 스크립트의 종료 코드 0은 PASS, 3은 UNVERIFIED, 4는 SKIPPED입니다.
#   .gitkeep만 있는 영역은 SKIPPED입니다.
set -uo pipefail
cd "$(git rev-parse --show-toplevel)" || exit 1
AREA="${1:-}"

finish() {
  echo "STATUS=$1"
  case "$1" in
    PASS|SKIPPED) exit 0 ;;
    FAIL) exit 1 ;;
    *) exit 3 ;;
  esac
}

run_check() {
  local result=0
  bash "scripts/checks/$AREA.sh" || result=$?
  case "$result" in
    0) finish PASS ;;
    3) finish UNVERIFIED ;;
    4) finish SKIPPED ;;
    *) finish FAIL ;;
  esac
}

case "$AREA" in
  docs)
    mapfile -t files < <({ echo README.md; git ls-files 'team-docs/*.md'; } | sort -u)
    python3 -I scripts/check-docs.py --root . "${files[@]}" && finish PASS || finish FAIL
    ;;
  ci)
    run_check
    ;;
  integration)
    if [ -f scripts/checks/integration.sh ]; then
      run_check
    fi
    echo "integration: scripts/checks/integration.sh가 아직 없어 실행하지 않습니다."
    finish SKIPPED
    ;;
  *)
    all="$(scripts/changed-areas.sh --all)" || finish FAIL
    if [[ -z "$AREA" || " $all " != *" $AREA "* ]]; then
      echo "사용법: scripts/check.sh <$all>" >&2
      exit 2
    fi
    real="$(git ls-files -- "$AREA/" | sed '/\(^\|\/\)\.gitkeep$/d')"
    if [ -z "$real" ]; then
      echo "$AREA: .gitkeep만 있어 검사하지 않습니다."
      finish SKIPPED
    fi
    if [ -f "scripts/checks/$AREA.sh" ]; then
      run_check
    fi
    echo "$AREA: 코드가 있으나 scripts/checks/$AREA.sh가 없어 검증하지 못했습니다."
    finish UNVERIFIED
    ;;
esac
