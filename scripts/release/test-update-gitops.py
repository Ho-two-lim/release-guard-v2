"""file:// 원격과 실제 Kustomize를 사용하는 Release 통합 검사입니다."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


RELEASE = Path(__file__).resolve().parent


class UpdateGitOpsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.repository("source")
        shutil.copytree(RELEASE, self.source / "scripts/release")
        for component in ("frontend", "backend"):
            folder = self.source / component
            folder.mkdir()
            (folder / "Dockerfile").write_text("FROM scratch\n")
            fixture = self.source / "scripts/release/fixtures" / component
            fixture.mkdir(parents=True, exist_ok=True)
            (fixture / "Dockerfile").write_text("FROM scratch\n")
        self.a = self.source_commit("README.md", "initial")
        self.git(self.source, "push", "origin", "main")

        gitops = self.repository("gitops")
        self.gitops_remote = self.root / "gitops.git"
        self.rosa = Path("deploy/rosa")
        (gitops / self.rosa).mkdir(parents=True)
        (gitops / self.rosa / "kustomization.yaml").write_text(
            "apiVersion: kustomize.config.k8s.io/v1beta1\nkind: Kustomization\n"
        )
        (gitops / self.rosa / "release-state.yaml").write_text("sourceCommit: ''\nfixture: false\n")
        database = gitops / "components/database"
        (database / "config").mkdir(parents=True)
        (database / "config/README.txt").write_text("migration configuration\n")
        (database / "kustomization.yaml").write_text(
            "apiVersion: kustomize.config.k8s.io/v1beta1\nkind: Kustomization\n"
            "configMapGenerator:\n- name: release-guard-database-config\n"
            "  files:\n  - config/README.txt\n"
        )
        with (gitops / self.rosa / "kustomization.yaml").open("a") as manifest:
            manifest.write("resources:\n- ../../components/database\n")
        (gitops / "scripts").mkdir()
        # GitOps 실행 경계에서 인수와 실제 렌더링을 검사합니다. 외부 스키마는 내려받지 않습니다.
        (gitops / "scripts/validate.sh").write_text(
            '#!/usr/bin/env bash\nset -euo pipefail\ncd "$(dirname "$0")/.."\n'
            'if grep -qx "fixture: true" deploy/rosa/release-state.yaml; then\n'
            '  [[ "$*" == "--strict --allow-fixture" ]]\n'
            'else\n  [[ $# == 0 || "$*" == --strict ]]\nfi\n'
            'kustomize build deploy/rosa >/dev/null\n'
            'if [[ -n "${RACE_REPO:-}" ]]; then git -C "$RACE_REPO" push origin main; fi\n'
        )
        self.commit(gitops, "initial GitOps")
        self.git(gitops, "push", "origin", "main")
        self.release(self.a, base="")
        self.assertEqual(self.state(), self.a)

    def run_command(self, cwd, *args, env=None, check=True):
        result = subprocess.run(
            args, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env
        )
        if check and result.returncode:
            self.fail(f"{args}: {result.returncode}\n{result.stdout}{result.stderr}")
        return result

    def git(self, cwd, *args):
        return self.run_command(cwd, "git", *args).stdout.strip()

    def repository(self, name):
        remote = self.root / f"{name}.git"
        self.git(self.root, "init", "--bare", "--initial-branch=main", str(remote))
        return self.clone(name, remote)

    def clone(self, name, remote):
        checkout = self.root / name
        self.git(self.root, "clone", remote.as_uri(), str(checkout))
        self.git(checkout, "config", "user.name", "Release Test")
        self.git(checkout, "config", "user.email", "release@example.invalid")
        return checkout

    def commit(self, checkout, message):
        self.git(checkout, "add", "--all")
        self.git(checkout, "commit", "-m", message)
        return self.git(checkout, "rev-parse", "HEAD")

    def source_commit(self, path, content):
        file = self.source / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content)
        return self.commit(self.source, f"change {path}")

    def head(self, branch="main"):
        return self.git(self.gitops_remote, "rev-parse", branch)

    def show(self, path, branch="main"):
        return self.git(self.gitops_remote, "show", f"{branch}:{path}")

    def state(self, branch="main"):
        state = self.show(self.rosa / "release-state.yaml", branch)
        return json.loads(state.splitlines()[0].partition(":")[2])

    def plan(self, sha, base=None, fixture=False):
        env = dict(os.environ, RELEASE_FIXTURE=str(fixture).lower(), REBUILD_ALL="false")
        plan = self.run_command(
            self.source, RELEASE / "detect.sh", self.state() if base is None else base, sha, env=env
        )
        return json.loads(plan.stdout)

    def targets(self, sha):
        return {entry["name"] for entry in self.plan(sha)["build"]}

    def write_artifacts(self, run, sha, plan):
        for entry in plan["build"]:
            name = entry["name"]
            path = run / f"release-digest-{name}"
            path.mkdir(parents=True)
            digest = hashlib.sha256(f"{sha}:{name}".encode()).hexdigest()
            (path / f"{name}.digest").write_text(f"sha256:{digest}\n")

    def release(self, sha, base=None, plan=None, fixture=False, expected_error=None, **extra):
        base = self.state() if base is None else base
        plan = self.plan(sha, base, fixture) if plan is None else plan
        self.git(self.source, "switch", "--detach", sha)
        with tempfile.TemporaryDirectory(dir=self.root) as run:
            run = Path(run)
            checkout = self.clone(str(run / "gitops"), self.gitops_remote)
            self.write_artifacts(run, sha, plan)
            env = dict(
                os.environ, LC_ALL="C", RELEASE_FIXTURE=str(fixture).lower(), GITOPS_PUSH_TOKEN="local-test",
                GITHUB_SHA=sha, GITHUB_SERVER_URL="https://example.invalid", GITHUB_RUN_ID="1",
                GITHUB_REPOSITORY="local/source", BASELINE=base,
                BUILD_PLAN=json.dumps(plan["build"]), CONFIG_PLAN=json.dumps(plan["config"]),
                **extra,
            )
            result = self.run_command(
                self.source, RELEASE / "update-gitops.sh", checkout, run,
                env=env, check=expected_error is None,
            )
            if expected_error is not None:
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(expected_error, result.stdout + result.stderr)
        self.git(self.source, "switch", "main")

    def test_s1_consecutive_releases(self):
        shas = []
        for component in ("frontend", "backend"):
            branch = f"feature-{component}"
            self.git(self.source, "switch", "-c", branch)
            self.source_commit(f"{component}/app", component)
            self.git(self.source, "switch", "main")
            self.git(self.source, "merge", "--no-ff", "--no-edit", branch)
            self.git(self.source, "push", "origin", "main")
            shas.append(self.git(self.source, "rev-parse", "HEAD"))
        b, c = shas
        self.release(b)
        self.assertEqual(self.state(), b)
        self.release(c)
        self.assertEqual(self.state(), c)

    def test_s2_build_failure_recovers_b_and_c(self):
        b = self.source_commit("frontend/app", "B")
        self.assertEqual(self.targets(b), {"frontend"})
        # 빌드 실패 시 Workflow는 update-gitops를 호출하지 않습니다.
        self.assertEqual(self.state(), self.a)
        c = self.source_commit("backend/app", "C")
        self.assertEqual(self.targets(c), {"frontend", "backend"})
        self.release(c)
        self.assertEqual(self.state(), c)

    def test_s3_cancel_before_update_reuses_baseline(self):
        b = self.source_commit("frontend/app", "B")
        initial = self.plan(b)
        head = self.head()
        # 빌드 산출물이 생겨도 갱신 Job 전에 취소되면 원격 기록이 그대로입니다.
        cancelled = self.root / "cancelled-run"
        self.write_artifacts(cancelled, b, initial)
        self.assertTrue((cancelled / "release-digest-frontend/frontend.digest").is_file())
        self.assertEqual(self.head(), head)
        self.assertEqual(self.plan(b), initial)
        self.release(b, plan=initial)
        self.assertEqual(self.state(), b)

    def test_s4_old_execution_is_ignored(self):
        b = self.source_commit("frontend/app", "B")
        c = self.source_commit("backend/app", "C")
        self.release(c)
        head = self.head()
        self.release(b, base=self.a)
        self.assertEqual(self.head(), head)

    def test_s4_diverged_execution_fails(self):
        b = self.source_commit("frontend/app", "B")
        self.release(b)
        head = self.head()
        self.git(self.source, "switch", "-c", "rewritten", self.a)
        c = self.source_commit("backend/app", "independent history")
        self.release(c, base=b, expected_error="조상 관계")
        self.assertEqual(self.head(), head)
        self.assertEqual(self.state(), b)

    def test_s4_changed_baseline_requires_all_jobs(self):
        b = self.source_commit("frontend/app", "B")
        c = self.source_commit("backend/app", "C")
        self.release(b)
        head = self.head()
        self.release(c, base=self.a, expected_error="Re-run all jobs")
        self.assertEqual(self.head(), head)
        self.release(c)
        self.assertEqual(self.state(), c)

    def test_s5_same_release_has_no_new_commit(self):
        b = self.source_commit("frontend/app", "B")
        plan = self.plan(b)
        self.release(b, plan=plan)
        head = self.head()
        self.release(b, plan=plan)
        self.assertEqual(self.head(), head)

    def test_s6_config_only_preserves_images(self):
        prior = self.show(self.rosa / "kustomization.yaml")
        b = self.source_commit("database/migrations/0001_init.sql", "select 1;\n")
        self.assertFalse(self.plan(b)["build"])
        self.release(b)
        self.assertEqual(self.show(self.rosa / "kustomization.yaml"), prior)
        self.assertEqual(self.show("components/database/config/0001_init.sql"), "select 1;")
        self.assertIn("config/0001_init.sql", self.show("components/database/kustomization.yaml"))
        self.assertEqual(self.state(), b)

    def test_s7_human_push_during_validation_is_preserved(self):
        human = self.clone("human", self.gitops_remote)
        (human / "manual.txt").write_text("human change\n")
        manual = self.commit(human, "manual GitOps change")
        b = self.source_commit("frontend/app", "B")
        self.release(b, expected_error="[rejected]", RACE_REPO=str(human))
        self.assertEqual(self.head(), manual)
        self.assertEqual(self.state(), self.a)
        self.release(b)
        self.assertEqual(self.show("manual.txt"), "human change")
        self.assertEqual(self.state(), b)

    def test_s8_digest_only_rollback_preserves_baseline(self):
        before = hashlib.sha256(f"{self.a}:frontend".encode()).hexdigest()
        b = self.source_commit("frontend/app", "B")
        self.release(b)
        rollback = self.clone("rollback", self.gitops_remote)
        self.git(rollback, "switch", "-c", "rollback")
        failed = self.head()
        # GitOps docs/rollback.md의 revert 후 장애 릴리스 상태를 복원하는 절차입니다.
        self.git(rollback, "revert", "--no-commit", failed)
        self.git(rollback, "checkout", failed, "--", str(self.rosa / "release-state.yaml"))
        self.assertEqual(
            self.git(rollback, "diff", "--cached", "--name-only"), str(self.rosa / "kustomization.yaml")
        )
        self.commit(rollback, "restore frontend digest only")
        self.run_command(rollback, "bash", "scripts/validate.sh", "--strict")
        self.git(rollback, "push", "origin", "HEAD:main")
        self.assertEqual(self.state(), b)
        c = self.source_commit("backend/app", "C")
        self.assertEqual(self.targets(c), {"backend"})
        self.release(c)
        self.assertIn(before, self.show(self.rosa / "kustomization.yaml"))
        self.assertEqual(self.state(), c)

    def test_s9_fixture_mixing_is_rejected(self):
        b = self.source_commit("frontend/app", "B")
        actual_plan = self.plan(b)
        fixture_plan = self.plan(b, "", fixture=True)
        head = self.head()
        self.release(b, plan=fixture_plan, expected_error="이미지 패키지")
        self.release(b, plan=actual_plan, fixture=True, expected_error="이미지 패키지")
        self.release(b, plan=fixture_plan, fixture=True, GITOPS_BRANCH="main", expected_error="브랜치")
        self.release(b, plan=actual_plan, GITOPS_BRANCH="release-fixture", expected_error="브랜치")
        self.assertEqual(self.head(), head)

        self.release(b, plan=fixture_plan, fixture=True)
        self.assertEqual(self.head(), head)
        self.assertEqual(self.state("release-fixture"), b)
        self.assertIn("release-guard-frontend-fixture", self.show(self.rosa / "kustomization.yaml", "release-fixture"))

        bad = self.clone("mixed-state", self.gitops_remote)
        state = bad / self.rosa / "release-state.yaml"
        state.write_text(state.read_text().replace("fixture: false", "fixture: true"))
        mixed = self.commit(bad, "inject fixture state into main")
        self.git(bad, "push", "origin", "main")
        self.release(b, plan=actual_plan, expected_error="fixture: true")
        self.assertEqual(self.head(), mixed)

        registry = self.source / "scripts/release/components.json"
        registry.write_text(registry.read_text().replace("release-guard-frontend\"", "release-guard-frontend-fixture\"", 1))
        c = self.commit(self.source, "invalid image registry")
        self.release(c, plan=actual_plan, expected_error="레지스트리")
        self.assertEqual(self.head(), mixed)

    def test_s10_rebuild_all_restores_rolled_back_image(self):
        migration = self.source_commit("database/migrations/0001_init.sql", "select 1;\n")
        self.release(migration)
        sha = self.source_commit("frontend/app", "B")
        self.release(sha)
        expected = self.show(self.rosa / "kustomization.yaml")
        rollback = self.clone("rebuild-rollback", self.gitops_remote)
        self.git(rollback, "switch", "-c", "rollback")
        failed = self.head()
        self.git(rollback, "revert", "--no-commit", failed)
        self.git(rollback, "checkout", failed, "--", str(self.rosa / "release-state.yaml"))
        rolled_back = self.commit(rollback, "restore frontend digest only")
        self.git(rollback, "push", "origin", "HEAD:main")
        self.assertNotEqual(self.show(self.rosa / "kustomization.yaml"), expected)
        self.assertFalse(self.targets(sha))

        output = self.root / "github-output"
        env = dict(os.environ, REBUILD_ALL="true", RELEASE_FIXTURE="false", GITHUB_OUTPUT=str(output))
        self.run_command(
            self.source, RELEASE / "detect.sh", "", sha, "--gitops", rollback, "--github-output", env=env
        )
        baseline, build, config = (line.partition("=")[2] for line in output.read_text().splitlines())
        self.assertEqual(baseline, sha)
        plan = {"build": json.loads(build), "config": json.loads(config)}
        self.assertEqual({item["name"] for item in plan["build"]}, {"frontend", "backend"})
        self.assertEqual([item["name"] for item in plan["config"]], ["database"])
        self.release(sha, base=baseline, plan=plan)
        restored = self.head()
        self.assertNotEqual(restored, rolled_back)
        images = self.show(self.rosa / "kustomization.yaml")
        for name in ("frontend", "backend"):
            digest = hashlib.sha256(f"{sha}:{name}".encode()).hexdigest()
            self.assertIn(f"digest: sha256:{digest}", images)
        self.assertEqual(self.state(), sha)
        self.release(sha, base=baseline, plan=plan)
        self.assertEqual(self.head(), restored)


if __name__ == "__main__":
    for tool in ("git", "kustomize"):
        if not shutil.which(tool):
            print(f"UNVERIFIED: {tool} 도구 없음")
            sys.exit(3)
    version = subprocess.check_output(["kustomize", "version"], text=True).strip()
    print(f"kustomize {version}", flush=True)
    if version != "v5.8.3":
        print("UNVERIFIED: kustomize v5.8.3이 필요합니다.")
        sys.exit(3)
    unittest.main(verbosity=2)
