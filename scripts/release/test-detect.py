"""임시 Git 저장소에서 Release 변경 감지의 JSON 계약을 검증합니다."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


RELEASE = Path(__file__).resolve().parent


class DetectTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.git("init", "-q")
        self.git("config", "user.name", "Release Test")
        self.git("config", "user.email", "release@example.invalid")
        self.base = self.commit({
            "scripts/release/components.json": (RELEASE / "components.json").read_text(),
            "frontend/Dockerfile": "",
            "backend/Dockerfile": "",
            "database/migrations/0001_init.sql": "",
            "monitoring/config.yaml": "",
        })

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def commit(self, files):
        for name, content in files.items():
            path = self.root / name
            if content is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
        self.git("add", "--all")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def detect(self, base, target="HEAD", fixture=False, *options):
        raw = subprocess.check_output(
            [RELEASE / "detect.sh", base, target, *options], cwd=self.root, text=True,
            env={**os.environ, "RELEASE_FIXTURE": str(fixture).lower()},
        )
        return json.loads(raw)

    def assert_targets(self, result, build=(), config=()):
        self.assertEqual([entry["name"] for entry in result["build"]], list(build))
        self.assertEqual([entry["name"] for entry in result["config"]], list(config))

    def test_full_release_without_baseline(self):
        self.assert_targets(self.detect(""), ("frontend", "backend"), ("database", "monitoring"))

    def test_missing_baseline_object(self):
        self.assert_targets(self.detect("a" * 40), ("frontend", "backend"), ("database", "monitoring"))

    def test_diverged_baseline(self):
        other = self.commit({"README.md": "other"})
        self.git("checkout", "-q", "--detach", self.base)
        self.commit({"frontend/source": "main"})
        self.assert_targets(self.detect(other), ("frontend", "backend"), ("database", "monitoring"))

    def test_single_component(self):
        self.commit({"backend/src/worker.py": "worker"})
        self.assert_targets(self.detect(self.base), ("backend",))

    def test_multiple_components(self):
        self.commit({"frontend/src/index.html": "html", "backend/src/worker.py": "worker"})
        self.assert_targets(self.detect(self.base), ("frontend", "backend"))

    def test_common_paths(self):
        self.commit({"shared/nested/settings.json": "{}"})
        result = self.detect(self.base)
        self.assert_targets(result, ("frontend", "backend"))
        self.assertTrue(all(entry["build_contexts"] == "shared=./shared" for entry in result["build"]))

    def test_component_markdown(self):
        self.commit({"frontend/README.md": "image content"})
        self.assert_targets(self.detect(self.base), ("frontend",))

    def test_config_only(self):
        self.commit({"monitoring/config.yaml": "config", "database/migrations/0001_init.sql": "sql"})
        self.assert_targets(self.detect(self.base), config=("database", "monitoring"))

    def test_deleted_config(self):
        self.commit({"database/migrations/0001_init.sql": None})
        self.assert_targets(self.detect(self.base), config=("database",))

    def test_docs_only(self):
        self.commit({"team-docs/nested/spec.txt": "spec", "README.md": "docs"})
        result = self.detect(self.base)
        self.assert_targets(result)
        self.assertTrue(result["skip_reason"])

    def test_ci_only(self):
        self.commit({".github/workflows/ci.yml": "ci", "scripts/release/detect.sh": "script"})
        self.assert_targets(self.detect(self.base))

    def test_missing_dockerfile_and_exact_target(self):
        target = self.commit({"frontend/Dockerfile": None})
        self.commit({"frontend/Dockerfile": "restored in working tree"})
        result = self.detect(self.base, target)
        self.assert_targets(result)
        self.assertIn("SKIPPED(Dockerfile 없음)", result["skip_reason"])

    def test_fixture_forces_fixture_images_only(self):
        self.commit({f"scripts/release/fixtures/{name}/Dockerfile": "" for name in ("frontend", "backend")})
        result = self.detect(self.base, fixture=True)
        self.assert_targets(result, ("frontend", "backend"))
        for item in result["build"]:
            self.assertEqual(item["dockerfile"], f"scripts/release/fixtures/{item['name']}/Dockerfile")
            self.assertTrue(item["image"].endswith(f"-{item['name']}-fixture"))
            self.assertNotIn("build_contexts", item)

    def test_pr_fixture_only_for_release_changes(self):
        base = self.commit({"scripts/release/fixtures/frontend/Dockerfile": ""})
        self.commit({"README.md": "docs"})
        self.assert_targets(self.detect("", "HEAD", True, "--fixture-base", base))
        self.commit({"scripts/release/detect.sh": "updated"})
        self.assert_targets(self.detect("", "HEAD", True, "--fixture-base", base), ("frontend",))

    def test_pr_fixture_for_release_workflow_change(self):
        base = self.commit({"scripts/release/fixtures/frontend/Dockerfile": ""})
        self.commit({".github/workflows/ci.yml": "unrelated workflow"})
        self.assert_targets(self.detect("", "HEAD", True, "--fixture-base", base))
        self.commit({".github/workflows/release-build.yml": "release build change"})
        self.assert_targets(self.detect("", "HEAD", True, "--fixture-base", base), ("frontend",))


if __name__ == "__main__":
    unittest.main()
