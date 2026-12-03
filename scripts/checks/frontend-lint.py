#!/usr/bin/env python3
"""Frontend(HTML, CSS, JavaScript) 정적 검사. 표준 라이브러리와 node만 사용합니다.

사용: frontend-lint.py [frontend 디렉터리]   (기본값: frontend)
검사: HTML 구조와 로컬 참조, CSS 구문, JavaScript 구문(node --check), 프레임워크 의존 금지.
종료 코드: 0 통과, 1 오류 있음
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
OPTIONAL_END = {"p", "li", "dt", "dd", "td", "th", "tr", "thead", "tbody", "tfoot", "option", "optgroup"}
FRAMEWORKS = {"react", "react-dom", "vue", "@angular/core", "svelte", "solid-js", "preact", "next", "nuxt"}
SKIP_DIRS = {"node_modules", ".git"}


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.errors, self.refs = [], [], []
        self.doctype = self.has_html = self.has_charset = False
        self.html_lang = self.title_text = None
        self.in_title = False

    def handle_decl(self, decl):
        self.doctype |= decl.strip().lower().startswith("doctype html")

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.has_html, self.html_lang = True, a.get("lang")
        if tag == "meta" and ("charset" in a):
            self.has_charset = True
        if tag == "title":
            self.in_title, self.title_text = True, ""
        for key in ("href", "src"):
            if tag in ("a", "link", "script", "img", "source") and a.get(key):
                self.refs.append((tag, a[key]))
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack and self.stack[-1] == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag in VOID:
            return
        if tag in self.stack:
            while self.stack and self.stack[-1] != tag:
                top = self.stack.pop()
                if top not in OPTIONAL_END:
                    self.errors.append(f"닫히지 않은 태그 <{top}> (</{tag}> 앞)")
            self.stack.pop()
        else:
            self.errors.append(f"짝이 없는 닫는 태그 </{tag}>")

    def handle_data(self, data):
        if self.in_title and self.title_text is not None:
            self.title_text += data


def check_html(path, root, errs, warns):
    p = Page()
    p.feed(path.read_text(encoding="utf-8"))
    p.close()
    for e in p.errors:
        errs.append(f"{path}: {e}")
    for t in p.stack:
        if t not in OPTIONAL_END and t not in ("html", "body", "head"):
            errs.append(f"{path}: 닫히지 않은 태그 <{t}>")
    if p.has_html:
        if not p.doctype:
            errs.append(f"{path}: <!doctype html>이 없습니다")
        if not p.html_lang:
            errs.append(f"{path}: <html lang>이 없습니다")
        if not p.has_charset:
            errs.append(f"{path}: <meta charset>이 없습니다")
        if not (p.title_text or "").strip():
            errs.append(f"{path}: <title>이 비어 있습니다")
    for tag, ref in p.refs:
        if re.match(r"^([a-z][a-z0-9+.-]*:|//|#)", ref, re.I):
            if re.match(r"^(https?:)?//", ref, re.I) and tag != "a":
                warns.append(f"{path}: 외부 리소스 참조 {ref}")
            continue
        target = ref.split("#")[0].split("?")[0]
        if not target:
            continue
        base = root / "src" if target.startswith("/") else path.parent
        dest = (base / target.lstrip("/")).resolve()
        if not dest.exists():
            (warns if target.startswith("/") else errs).append(f"{path}: 참조 대상이 없습니다 {ref}")


def check_css(path, errs):
    text = path.read_text(encoding="utf-8")
    if text.count("/*") != text.count("*/"):
        errs.append(f"{path}: 주석이 닫히지 않았습니다")
        return
    body = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    body = re.sub(r'"(\\.|[^"\\])*"|\'(\\.|[^\'\\])*\'', '""', body)
    depth = 0
    for ch in body:
        depth += (ch == "{") - (ch == "}")
        if depth < 0:
            break
    if depth != 0:
        errs.append(f"{path}: 중괄호 짝이 맞지 않습니다")


def node_check(path, errs):
    if subprocess.run(["node", "--check", str(path)], capture_output=True).returncode == 0:
        return
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "m.mjs"
        shutil.copyfile(path, copy)
        r = subprocess.run(["node", "--check", str(copy)], capture_output=True, text=True)
    if r.returncode != 0:
        errs.append(f"{path}: JavaScript 구문 오류\n{r.stderr.strip()}")


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "frontend")
    errs, warns = [], []
    files = [p for p in root.rglob("*") if p.is_file() and not (set(p.parts) & SKIP_DIRS)]
    html = [p for p in files if p.suffix in (".html", ".htm")]
    css = [p for p in files if p.suffix == ".css"]
    js = [p for p in files if p.suffix in (".js", ".mjs")]
    if js and not shutil.which("node"):
        print("node가 없어 JavaScript를 검사하지 못했습니다.")
        return 1
    for p in html:
        check_html(p, root, errs, warns)
    for p in css:
        check_css(p, errs)
    for p in js:
        node_check(p, errs)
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
    print(f"검사 파일: HTML {len(html)}, CSS {len(css)}, JavaScript {len(js)} / 오류 {len(errs)}, 주의 {len(warns)}")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
