#!/usr/bin/env python3
"""검사 결과를 종합해 통과 여부를 판정합니다.

사용: ci-gate.py [--jobs "meta=success checks=success"] "naming=PASS docs=PASS ..."
판정: FAIL 또는 UNVERIFIED가 하나라도 있으면 실패입니다. UNVERIFIED와 SKIPPED는 검증 성공으로 세지 않습니다.
      SKIPPED는 검사할 코드가 없는 영역에만 허용되며 실패 사유가 아닙니다.
      선행 Job 결과가 success가 아니면 실패입니다.
종료 코드: 0 통과, 1 실패
"""
import argparse
import os
import sys

VALID = {"PASS", "FAIL", "UNVERIFIED", "SKIPPED"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", default="")
    ap.add_argument("statuses", nargs="?", default="")
    a = ap.parse_args()
    lines, bad = [], False

    for item in a.jobs.split():
        name, _, res = item.partition("=")
        ok = res == "success"
        bad |= not ok
        lines.append(f"| job:{name} | {'PASS' if ok else 'FAIL'} ({res}) |")

    pairs = [p.partition("=") for p in a.statuses.split()]
    if not pairs and not a.jobs:
        lines.append("| (결과 없음) | FAIL |")
        bad = True
    passed = 0
    for name, _, st in pairs:
        if st not in VALID:
            st, bad = "FAIL", True
        if st in ("FAIL", "UNVERIFIED"):
            bad = True
        passed += st == "PASS"
        lines.append(f"| {name} | {st} |")

    table = ["| 항목 | 결과 |", "|---|---|", *lines]
    verdict = "ci-gate: FAIL" if bad else "ci-gate: PASS"
    text = "\n".join(table) + f"\n\n{verdict}"
    print(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
