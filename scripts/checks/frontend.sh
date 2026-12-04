#!/usr/bin/env bash
# Frontend 검사: 정적 분석(HTMLHint, Stylelint, ESLint), 프로젝트 정책 검사, 단위 테스트(node --test).
# scripts/check.sh frontend가 호출합니다. 도구 버전은 scripts/lint/package-lock.json으로 고정하며,
# 로컬과 CI 모두 `npm ci`로 같은 버전을 설치합니다.
set -uo pipefail
cd "$(git rev-parse --show-toplevel)" || exit 1
rc=0
LINT=scripts/lint
BIN="$LINT/node_modules/.bin"

command -v node >/dev/null && command -v npm >/dev/null || { echo "node와 npm이 필요합니다."; exit 1; }
if [ ! -x "$BIN/eslint" ] || [ "$LINT/package-lock.json" -nt "$LINT/node_modules/.package-lock.json" ]; then
  npm ci --prefix "$LINT" --ignore-scripts --no-audit --no-fund --loglevel=error || { echo "검사 도구 설치에 실패했습니다."; exit 1; }
fi

find_files() { find frontend \( -name node_modules -o -name .git \) -prune -o -type f "$@" -print 2>/dev/null | sort; }

mapfile -t html < <(find_files \( -name '*.html' -o -name '*.htm' \))
mapfile -t css < <(find_files -name '*.css')
mapfile -t js < <(find_files \( -name '*.js' -o -name '*.mjs' \))

echo "검사 파일: HTML ${#html[@]}, CSS ${#css[@]}, JavaScript ${#js[@]}"
[ ${#html[@]} -eq 0 ] || "$BIN/htmlhint" --config "$LINT/.htmlhintrc" "${html[@]}" || rc=1
[ ${#css[@]} -eq 0 ] || "$BIN/stylelint" --config "$LINT/stylelint.config.mjs" "${css[@]}" || rc=1
[ ${#js[@]} -eq 0 ] || "$BIN/eslint" --config "$LINT/eslint.config.mjs" "${js[@]}" || rc=1

python3 -I scripts/checks/frontend-policy.py frontend || rc=1

mapfile -t tests < <(find_files \( -name '*.test.js' -o -name '*.test.mjs' \) | grep '^frontend/tests/')
if [ ${#tests[@]} -gt 0 ]; then
  node --test "${tests[@]}" || rc=1
else
  echo "frontend/tests에 단위 테스트(*.test.js)가 없어 실행하지 않았습니다."
fi
exit $rc
