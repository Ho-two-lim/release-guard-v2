#!/usr/bin/env python3
"""Frontend 프로젝트 정책 검사. 정적 분석 도구가 보장하지 않는 항목만 검사합니다.

사용: frontend-policy.py [frontend 디렉터리]   (기본값: frontend)
검사: HTML의 <meta charset>, 로컬 리소스 참조 대상 존재, frontend/package.json의 프레임워크 의존 금지.
종료 코드: 0 통과, 1 오류 있음
"""
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

FRAMEWORKS = {"react", "react-dom", "vue", "@angular/core", "svelte", "solid-js", "preact", "next", "nuxt"}
SKIP_DIRS = {"node_modules", ".git"}
REF_TAGS = {"a", "link", "script", "img", "source"}


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs, self.has_charset, self.has_html = [], False, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.has_html |= tag == "html"
        self.has_charset |= tag == "meta" and "charset" in a
        for key in ("href", "src"):
            if tag in REF_TAGS and a.get(key):
                self.refs.append((tag, a[key]))

    handle_startendtag = handle_starttag


def check_html(path, root, errs, warns):
    p = Page()
    p.feed(path.read_text(encoding="utf-8"))
    if p.has_html and not p.has_charset:
        errs.append(f"{path}: <meta charset>이 없습니다")
    for tag, ref in p.refs:
        if re.match(r"^([a-z][a-z0-9+.-]*:|//|#)", ref, re.I):
            if re.match(r"^(https?:)?//", ref, re.I) and tag != "a":
                warns.append(f"{path}: 외부 리소스 참조 {ref}")
            continue
        target = ref.split("#")[0].split("?")[0]
        if not target:
            continue
        # 루트 상대 경로(/x)는 배포 시 웹 루트가 frontend/src라고 가정하며, 없으면 주의로만 표시합니다.
        base = root / "src" if target.startswith("/") else path.parent
        if not (base / target.lstrip("/")).resolve().exists():
            (warns if target.startswith("/") else errs).append(f"{path}: 참조 대상이 없습니다 {ref}")


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "frontend")
    errs, warns = [], []
    files = [p for p in root.rglob("*.htm*") if p.is_file() and not (set(p.parts) & SKIP_DIRS)]
    for p in files:
        check_html(p, root, errs, warns)
    pkg = root / "package.json"
    if pkg.is_file():
        data = json.loads(pkg.read_text(encoding="utf-8"))
        deps = set(data.get("dependencies", {})) | set(data.get("devDependencies", {}))
        for d in sorted(deps & FRAMEWORKS):
            errs.append(f"{pkg}: Frontend 프레임워크 의존은 사용하지 않습니다 ({d})")
    for w in warns:
        print(f"주의: {w}")
    for e in errs:
        print(f"오류: {e}")
    print(f"정책 검사: HTML {len(files)} / 오류 {len(errs)}, 주의 {len(warns)}")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
