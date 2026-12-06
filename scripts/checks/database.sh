#!/usr/bin/env bash
set -euo pipefail
python3 -I - <<'PYTHON'
import re
import subprocess
import sys

tracked = subprocess.check_output(["git", "ls-files", "-z", "--", "database/migrations/"])
numbers = set()
for path in tracked.decode(errors="surrogateescape").split("\0"):
    if not path or path == "database/migrations/.gitkeep":
        continue
    match = re.fullmatch(r"database/migrations/([0-9]{4})_[A-Za-z0-9_.-]+\.sql", path)
    if not match:
        sys.exit(f"마이그레이션 파일 형식 오류: {path}")
    number = int(match[1])
    if number in numbers:
        sys.exit(f"마이그레이션 번호 중복: {number:04d}")
    numbers.add(number)
for expected, number in enumerate(sorted(numbers), 1):
    if expected != number:
        sys.exit(f"마이그레이션 번호 누락: {expected:04d}")
PYTHON
mapfile -d '' -t files < <(git ls-files -z 'database/*.sql')
if (( ${#files[@]} == 0 )); then
  exit 4
fi
if ! command -v sqlfluff >/dev/null; then
  echo "UNVERIFIED: sqlfluff 도구 없음"
  exit 3
fi
sqlfluff lint --dialect postgres "${files[@]}"
