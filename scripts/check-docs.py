#!/usr/bin/env python3
"""Markdown 문서 검사(표준 라이브러리만 사용). 링크, 앵커, 제목, 코드 블록, 이미지 설명을 검사합니다.

사용: check-docs.py [--root <디렉터리>] [파일...]
파일을 주지 않으면 root 아래의 모든 .md를 검사합니다. 실패가 있으면 종료 코드 1입니다.
"""
import argparse
import re
import sys
from pathlib import Path

LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
IMG = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)")
HEAD = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")


def slug(title):
    s = re.sub(r"[`*_~]", "", title.strip().lower())
    s = re.sub(r"[^\w\- 가-힣]", "", s)
    return s.replace(" ", "-")


def scan(path):
    """(제목 목록, 본문 줄 목록, 코드 블록 오류)를 반환합니다. 코드 블록 안은 본문에서 제외합니다."""
    heads, body, errs, fence = [], [], [], None
    for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        m = re.match(r"^(```+|~~~+)(.*)$", line)
        if m:
            if fence is None:
                fence = m.group(1)[:3]
                if not m.group(2).strip():
                    errs.append((no, "코드 블록에 언어 표시가 없습니다"))
            elif line.startswith(fence):
                fence = None
            continue
        if fence is None:
            body.append((no, line))
            h = HEAD.match(line)
            if h:
                heads.append((no, len(h.group(1)), h.group(2)))
    if fence is not None:
        errs.append((0, "코드 블록이 닫히지 않았습니다"))
    return heads, body, errs


def check(path, root, cache):
    out = []
    heads, body, errs = cache[path]
    out += [(n, m) for n, m in errs]
    if sum(1 for _, lv, _ in heads if lv == 1) != 1:
        out.append((0, "H1은 정확히 하나여야 합니다"))
    prev = 0
    for no, lv, _ in heads:
        if prev and lv > prev + 1:
            out.append((no, f"제목 단계가 건너뛰어졌습니다(H{prev} 다음 H{lv})"))
        prev = lv
    for no, line in body:
        for alt, _ in IMG.findall(line):
            if not alt.strip():
                out.append((no, "이미지 대체 텍스트가 없습니다"))
        for target in LINK.findall(line) + [t for _, t in IMG.findall(line)]:
            if re.match(r"^[a-z]+:", target) and not target.startswith("file:"):
                continue
            if target.startswith("/"):
                out.append((no, f"절대 경로 링크입니다: {target}"))
                continue
            file_part, _, anchor = target.partition("#")
            dest = path if not file_part else (path.parent / file_part).resolve()
            if not dest.exists():
                out.append((no, f"링크 대상이 없습니다: {target}"))
            elif anchor and dest.suffix == ".md":
                if dest not in cache:
                    cache[dest] = scan(dest)
                if anchor not in {slug(t) for _, _, t in cache[dest][0]}:
                    out.append((no, f"앵커가 없습니다: {target}"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("files", nargs="*")
    a = ap.parse_args()
    root = Path(a.root).resolve()
    files = [Path(f).resolve() for f in a.files] or sorted(
        p for p in root.rglob("*.md") if ".git" not in p.parts and "references" not in p.parts
    )
    cache = {f: scan(f) for f in files}
    total = 0
    for f in files:
        for no, msg in check(f, root, cache):
            total += 1
            print(f"{f.relative_to(root)}:{no}: {msg}")
    print(f"검사 {len(files)}개 파일, 문제 {total}건")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
