#!/usr/bin/env bash
# Frontend 검사: 정적 검사와 단위 테스트(node --test). scripts/check.sh frontend가 호출합니다.
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"
rc=0

python3 -I scripts/checks/frontend-lint.py frontend || rc=1

mapfile -t tests < <(find frontend/tests -type f \( -name '*.test.js' -o -name '*.test.mjs' \) 2>/dev/null | sort)
if [ ${#tests[@]} -gt 0 ]; then
  command -v node >/dev/null || { echo "node가 없어 단위 테스트를 실행하지 못했습니다."; exit 1; }
  node --test "${tests[@]}" || rc=1
else
  echo "frontend/tests에 단위 테스트(*.test.js)가 없어 실행하지 않았습니다."
fi
exit $rc
