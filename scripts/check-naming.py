#!/usr/bin/env python3
"""브랜치 이름과 PR 제목 규칙을 검사합니다.

사용: check-naming.py --branch <이름> [--title <PR 제목>] [--base <대상 브랜치>]
브랜치: <type>/<kebab>   PR 제목: <type>(<scope>): <한국어 요약>
두 검사는 서로 독립적입니다. 브랜치는 담당 영역을, PR 제목 type은 변경 목적을 나타냅니다.
예외: head가 main이고 base가 develop인 PR(릴리스 병합 커밋 역반영)은 브랜치 이름 검사를 생략합니다. 제목 검사는 유지합니다.
종료 코드: 0 통과, 1 위반
"""
import argparse
import re
import sys

TYPES = "feat|fix|refactor|docs|chore|ci|test"
SCOPES = "backend|frontend|database|monitoring|scripts|docs|ci|gitops|common"
BRANCH = re.compile(rf"^({TYPES})/[a-z][a-z0-9]*(-[a-z0-9]+)*$")
TITLE = re.compile(rf"^({TYPES})\(({SCOPES})\): (.+)$")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--branch", required=True)
    ap.add_argument("--title", default="")
    ap.add_argument("--base", default="")
    a = ap.parse_args()
    errs = []
    sync_back = a.branch == "main" and a.base == "develop"
    if not sync_back and not BRANCH.match(a.branch):
        errs.append(f"브랜치 이름이 규칙에 맞지 않습니다: {a.branch} (형식: <type>/<kebab>)")
    if a.title:
        tm = TITLE.match(a.title)
        if not tm:
            errs.append(f"PR 제목이 규칙에 맞지 않습니다: {a.title} (형식: <type>(<scope>): <한국어 요약>)")
        else:
            if not re.search(r"[가-힣]", tm.group(3)):
                errs.append("PR 제목의 요약에 한국어가 없습니다.")
    for e in errs:
        print(f"위반: {e}")
    if not errs:
        print("브랜치와 PR 제목 규칙을 만족합니다.")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
