#!/usr/bin/env bash
# 영역별 검사. 로컬과 CI가 같은 스크립트를 사용합니다.
# 사용: scripts/check.sh <backend|frontend|database|monitoring|docs|ci|integration>
# 마지막 줄에 STATUS=<PASS|FAIL|UNVERIFIED|SKIPPED>를 출력합니다.
# 종료 코드: PASS, SKIPPED는 0 / FAIL은 1 / UNVERIFIED는 3 / 사용 오류는 2
#
# 컴포넌트 검사 연결: scripts/checks/<영역>.sh 파일을 추가하면 해당 영역 검사로 실행됩니다.
#   종료 코드 0이면 PASS, 아니면 FAIL입니다. 실제 코드가 있는데 이 파일이 없으면 UNVERIFIED입니다.
#   .gitkeep만 있는 영역은 SKIPPED입니다.
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"
AREA="${1:-}"

finish() {
  echo "STATUS=$1"
  case "$1" in
    PASS|SKIPPED) exit 0 ;;
    FAIL) exit 1 ;;
    *) exit 3 ;;
  esac
}

case "$AREA" in
  docs)
    mapfile -t files < <({ echo README.md; git ls-files 'team-docs/*.md'; } | sort -u)
    python3 -I scripts/check-docs.py --root . "${files[@]}" && finish PASS || finish FAIL
    ;;
  ci)
    rc=0
    for f in scripts/*.sh scripts/checks/*.sh; do
      [ -e "$f" ] || continue
      bash -n "$f" || { echo "구문 오류: $f"; rc=1; }
    done
    for f in scripts/*.py scripts/checks/*.py; do
      [ -e "$f" ] || continue
      python3 -I -c 'import ast,sys; ast.parse(open(sys.argv[1], encoding="utf-8").read())' "$f" || { echo "구문 오류: $f"; rc=1; }
    done
    [ -f .github/workflows/ci.yml ] || { echo "ci.yml이 없습니다."; rc=1; }
    [ $rc = 0 ] && finish PASS || finish FAIL
    ;;
  backend|frontend|database|monitoring)
    real="$(git ls-files "$AREA" | grep -v -E '(^|/)\.gitkeep$' || true)"
    if [ -z "$real" ]; then
      echo "$AREA: .gitkeep만 있어 검사하지 않습니다."
      finish SKIPPED
    fi
    if [ -f "scripts/checks/$AREA.sh" ]; then
      bash "scripts/checks/$AREA.sh" && finish PASS || finish FAIL
    fi
    echo "$AREA: 코드가 있으나 scripts/checks/$AREA.sh가 없어 검증하지 못했습니다."
    finish UNVERIFIED
    ;;
  integration)
    # 통합 테스트는 develop Push 통합 CI에서만 실행합니다. 테스트가 아직 없으면 SKIPPED입니다.
    if [ -f scripts/checks/integration.sh ]; then
      bash scripts/checks/integration.sh && finish PASS || finish FAIL
    fi
    echo "integration: scripts/checks/integration.sh가 아직 없어 실행하지 않습니다."
    finish SKIPPED
    ;;
  *)
    echo "사용법: scripts/check.sh <backend|frontend|database|monitoring|docs|ci|integration>" >&2
    exit 2
    ;;
esac
