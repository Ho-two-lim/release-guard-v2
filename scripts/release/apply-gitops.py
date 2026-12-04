"""Release 계획과 검증된 Digest를 GitOps 작업 트리에 반영합니다."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


gitops = Path(sys.argv[1]).resolve()
artifacts = Path(sys.argv[2]).resolve()
builds = json.loads(os.environ["BUILD_PLAN"])
configs = json.loads(os.environ["CONFIG_PLAN"])
fixture = os.environ["RELEASE_FIXTURE"] == "true"
registry = json.loads(Path("scripts/release/components.json").read_text(encoding="utf-8"))
images = {entry["name"]: entry for entry in registry["components"] if entry["kind"] == "image"}
if any(entry["image"].endswith("-fixture") for entry in images.values()):
    sys.exit("레지스트리에는 실제 이미지 패키지만 지정할 수 있습니다.")
if fixture and configs:
    sys.exit("Fixture는 서비스 설정을 갱신할 수 없습니다.")
for entry in builds:
    source = images.get(entry["name"])
    if not source or entry["gitops_image_name"] != source["gitops_image_name"]:
        sys.exit(f"{entry['name']}: 등록되지 않은 이미지 별칭")
    expected = source["image"] + ("-fixture" if fixture else "")
    if entry["image"] != expected:
        sys.exit(f"{entry['name']}: Release 모드와 이미지 패키지가 일치하지 않습니다.")
if fixture and {entry["name"] for entry in builds} != {
    name for name, entry in images.items() if "fixture_smoke_path" in entry
}:
    sys.exit("Fixture 계획에는 등록된 모든 fixture 이미지가 필요합니다.")
if "--check-plan" in sys.argv[3:]:
    sys.exit(0)

names = [entry["name"] for entry in builds + configs]
kind = "·".join(label for entries, label in ((builds, "이미지"), (configs, "설정")) if entries)
message = [
    f"chore(gitops): {', '.join(names)} {kind} 갱신",
    "",
    f"소스 Commit: {os.environ['GITHUB_SHA']}",
    f"워크플로: {os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}"
    f"/actions/runs/{os.environ['GITHUB_RUN_ID']}",
]

for entry in builds:
    name = entry["name"]
    digest = (artifacts / f"release-digest-{name}" / f"{name}.digest").read_text().strip()
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        sys.exit(f"{name}: 잘못된 Digest")
    subprocess.run([
        "kustomize", "edit", "set", "image",
        f"{entry['gitops_image_name']}={entry['image']}@{digest}",
    ], cwd=gitops / "deploy/rosa", check=True)
    message.append(f"{name}: {digest}")

for entry in configs:
    directory = gitops / "components" / entry["name"] / "config"
    directory.mkdir(parents=True, exist_ok=True)
    copied = []
    for source, name in entry["files"].items():
        source = Path(source)
        target = directory / name
        if source.is_file():
            shutil.copyfile(source, target)
            copied.append(name)
    if entry["name"] == "database" and copied:
        component_dir = directory.parent
        rendered = subprocess.check_output(["kustomize", "build", "."], cwd=component_dir, text=True)
        missing = [
            name for name in copied if not re.search(rf"^  {re.escape(name)}:", rendered, re.MULTILINE)
        ]
        if missing:
            subprocess.run([
                "kustomize", "edit", "add", "configmap", "release-guard-database-config",
                *(f"--from-file=config/{name}" for name in missing),
            ], cwd=component_dir, check=True)

(gitops / "deploy/rosa/release-state.yaml").write_text(
    f"sourceCommit: {json.dumps(os.environ['GITHUB_SHA'])}\nfixture: {str(fixture).lower()}\n",
    encoding="utf-8",
)
print("\n".join(message))
