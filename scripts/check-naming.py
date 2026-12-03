#!/usr/bin/env python3
"""브랜치 이름과 PR 제목 규칙을 검사합니다.

사용: check-naming.py --branch <이름> [--title <PR 제목>]
브랜치: <type>/<Issue 번호>-<kebab>   PR 제목: <type>(<scope>): <한국어 요약>
종료 코드: 0 통과, 1 위반
"""
import argparse
import re
import sys

TYPES = "feat|fix|refactor|docs|chore|ci|test"
SCOPES = "backend|frontend|database|monitoring|scripts|docs|ci|gitops|common"
BRANCH = re.compile(rf"^({TYPES})/[0-9]+-[a-z0-9]+(-[a-z0-9]+)*$")
TITLE = re.compile(rf"^({TYPES})\(({SCOPES})\): (.+)$")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--branch", required=True)
    ap.add_argument("--title", default="")
    a = ap.parse_args()
    errs = []
    bm = BRANCH.match(a.branch)
    if not bm:
        errs.append(f"브랜치 이름이 규칙에 맞지 않습니다: {a.branch} (형식: <type>/<Issue 번호>-<kebab>)")
    if a.title:
        tm = TITLE.match(a.title)
        if not tm:
            errs.append(f"PR 제목이 규칙에 맞지 않습니다: {a.title} (형식: <type>(<scope>): <한국어 요약>)")
        else:
            if not re.search(r"[가-힣]", tm.group(3)):
                errs.append("PR 제목의 요약에 한국어가 없습니다.")
            if bm and bm.group(1) != tm.group(1):
                errs.append(f"브랜치 type({bm.group(1)})과 PR 제목 type({tm.group(1)})이 다릅니다.")
    for e in errs:
        print(f"위반: {e}")
    if not errs:
        print("브랜치와 PR 제목 규칙을 만족합니다.")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
