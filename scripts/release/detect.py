"""소스 트리를 비교해 Release matrix와 설정 복사 대상을 출력합니다."""
import argparse
import fnmatch
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def git(*args):
    return subprocess.run(
        ["git", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False
    )


def matches(path, patterns):
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def plan(base, target, fixture, fixture_base=None):
    target = git("rev-parse", "--verify", "--end-of-options", f"{target}^{{commit}}")
    target.check_returncode()
    target = target.stdout.decode().strip()
    registry = json.loads(git("show", f"{target}:scripts/release/components.json").stdout)
    if fixture and fixture_base is not None:
        diff = git(
            "diff", "--name-only", "-z", fixture_base, target, "--",
            "scripts/release/", ":(glob).github/workflows/release*.yml",
        )
        diff.check_returncode()
        if not diff.stdout:
            return {"build": [], "config": [], "skip_reason": "Fixture 관련 변경 없음"}
    base_exists = base and git("cat-file", "-e", f"{base}^{{commit}}").returncode == 0
    ancestry = git("merge-base", "--is-ancestor", base, target) if base_exists else None
    if ancestry and ancestry.returncode > 1:
        ancestry.check_returncode()
    full = not ancestry or ancestry.returncode == 1
    tree = git("ls-tree", "-r", "--name-only", "-z", target)
    tree.check_returncode()
    tracked = set(tree.stdout.decode(errors="surrogateescape").split("\0"))
    paths = []
    if not full:
        diff = git("diff", "--no-renames", "--name-only", "-z", base, target, "--")
        diff.check_returncode()
        paths = [
            path for path in diff.stdout.decode(errors="surrogateescape").split("\0")
            if path and not matches(path, ["team-docs/**", "README.md", ".github/**", "scripts/**"])
        ]

    result = {"build": [], "config": [], "skip_reason": ""}
    skipped = []
    for component in registry["components"]:
        image = component["kind"] == "image"
        if fixture and (not image or "fixture_smoke_path" not in component):
            continue
        patterns = component["paths"] + (registry["common_paths"] if image else [])
        if not fixture and not full and not any(matches(path, patterns) for path in paths):
            continue
        if image:
            entry = dict(component)
            if fixture:
                entry["context"] = f"scripts/release/fixtures/{entry['name']}"
                entry["dockerfile"] = f"{entry['context']}/Dockerfile"
                entry["image"] += "-fixture"
            elif matches("shared/", registry["common_paths"]) and any(
                path.startswith("shared/") for path in tracked
            ):
                entry["build_contexts"] = "shared=./shared"
            if entry["dockerfile"] in tracked:
                result["build"].append(entry)
            else:
                skipped.append(f"{entry['name']}: SKIPPED(Dockerfile 없음)")
        else:
            files = component.get("files", {})
            if pattern := component.get("file_glob"):
                files = {
                    path: Path(path).name for path in sorted(tracked.union(paths))
                    if matches(path, [pattern]) and Path(path).parent == Path(pattern).parent
                }
            if files and any(path in tracked or path in paths for path in files):
                result["config"].append({**component, "files": files})
    if not result["build"] and not result["config"] and not skipped:
        skipped.append("배포 대상 변경 없음")
    result["skip_reason"] = ", ".join(skipped)
    return result


def state_value(gitops, key):
    state = Path(gitops) / "deploy/rosa/release-state.yaml"
    if state.exists():
        for line in state.read_text(encoding="utf-8").splitlines():
            if line.startswith(f"{key}:"):
                return line.partition(":")[2].partition("#")[0].strip()
    return ""


def state_source(gitops):
    value = state_value(gitops, "sourceCommit")
    if value in ("", "''", '""'):
        return ""
    if re.fullmatch(r"""(?P<quote>["']?)[0-9a-f]{40}(?P=quote)""", value):
        return value.strip("'\"")
    sys.exit("release-state.yaml: 잘못된 sourceCommit")


def state_fixture(gitops):
    value = state_value(gitops, "fixture").lower()
    if value not in ("", "true", "false"):
        sys.exit("release-state.yaml: 잘못된 fixture")
    return value == "true"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("target")
    parser.add_argument("--gitops")
    parser.add_argument("--github-output", action="store_true")
    parser.add_argument("--fixture-base")
    args = parser.parse_args()
    fixture = os.environ.get("RELEASE_FIXTURE") == "true"
    base = state_source(args.gitops) if args.gitops and not fixture else args.base
    # 전체 감지에서도 GitOps 갱신의 동시성 검사는 실제 기준을 사용합니다.
    detect_base = "" if os.environ.get("REBUILD_ALL") == "true" else base
    result = plan(detect_base, args.target, fixture, args.fixture_base)
    if not args.github_output:
        print(json.dumps(result))
        return
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"baseline={base}", file=output)
        for key in ("build", "config"):
            print(f"{key}={json.dumps(result[key], separators=(',', ':'))}", file=output)
    if result["skip_reason"]:
        print(result["skip_reason"])
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print(result["skip_reason"], file=summary)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--state-source":
        print(state_source(sys.argv[2]))
    elif len(sys.argv) == 3 and sys.argv[1] == "--state-fixture":
        print(str(state_fixture(sys.argv[2])).lower())
    else:
        main()
