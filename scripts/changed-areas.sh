#!/usr/bin/env bash
# 기준 ref 대비 CI 영역을 출력합니다. --all은 통합 CI의 전체 영역을 출력합니다.
set -euo pipefail
base="${1:?기준 ref 또는 --all이 필요합니다. 예: origin/develop}"
cd "$(git rev-parse --show-toplevel)" || exit 1
exec python3 -I - "$base" <<'PY'
"""기존 CI 영역 분류에 레지스트리 컴포넌트와 공통 경로를 연결합니다."""
import fnmatch
import json
from pathlib import Path
import subprocess
import sys


registry = json.loads(Path("scripts/release/components.json").read_text(encoding="utf-8"))
components = {entry["name"]: entry["kind"] for entry in registry["components"]}
areas = [*sorted(components), "docs", "ci"]
base = sys.argv[1]

if base == "--all":
    print(*areas, "integration")
    sys.exit()

changed = subprocess.check_output(
    ["git", "diff", "--no-renames", "--name-only", "-z", f"{base}...HEAD", "--"]
)
seen = set()
for path in changed.decode(errors="surrogateescape").split("\0"):
    root = path.split("/")[0]
    if root in components:
        seen.add(root)
    if root == "team-docs" or path == "README.md":
        seen.add("docs")
    if root in (".github", "scripts") or path in (".node-version", ".python-version"):
        seen.add("ci")
    if path.startswith(("scripts/lint/", "scripts/checks/frontend")):
        seen.add("frontend")
    for name in components:
        if path.startswith(f"scripts/checks/{name}."):
            seen.add(name)
    if any(fnmatch.fnmatchcase(path, pattern) for pattern in registry["common_paths"]):
        seen.update(name for name, kind in components.items() if kind == "image")

print(*(area for area in areas if area in seen))
PY
