"""워크플로 외부 uses 참조에 전체 SHA와 버전 주석을 요구합니다."""
from pathlib import Path
import re
import sys

uses = re.compile(r"^\s*(?:-\s*)?uses\s*:\s*(\S+)(.*)$")
pinned = re.compile(r"[^@]+@[0-9a-f]{40}")
version = re.compile(r"\s+#\s*v\d+(?:\.\d+)*\s*$")
failed = False
for path in sorted(Path(".github/workflows").glob("*.y*ml")):
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        match = uses.fullmatch(line)
        if not match:
            continue
        ref, comment = match.groups()
        ref = ref.strip("\"'")
        if ref.startswith("./"):
            continue
        if not pinned.fullmatch(ref) or not version.fullmatch(comment):
            print(f"{path}:{number}: Action 전체 SHA와 버전 주석이 필요합니다.")
            failed = True
sys.exit(failed)
