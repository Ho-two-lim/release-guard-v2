"""CI packaging contract; no cluster, registry or actual container build required."""

from manifest_fixture import fixture_dir, FIXTURE_NS
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = {
    "rg.py",
    "model.py",
    "cluster.py",
    "probe.py",
    "store.py",
    "worker.py",
    "manager.py",
    "index.html",
}
MANIFEST_ENV = {
    "NAMESPACE",
    "RG_PREFIX",
    "RG_LABEL",
    "RG_BUILT",
    "RG_IMAGE",
    "RG_PG_IMAGE",
    "RG_POSTGREST_IMAGE",
    "RG_AUTH_MODE",
    "RG_IMAGE_PULL_SECRET",
}


class Packaging(unittest.TestCase):
    def generate(self, out, **overrides):
        env = {k: v for k, v in os.environ.items() if k not in MANIFEST_ENV}
        env.update(overrides)
        subprocess.run(
            [sys.executable, str(ROOT / "generate.py"), "--output-dir", str(out)],
            cwd=out,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )

    def items(self, path):
        return json.loads(path.read_text(encoding="utf-8"))["items"]

    def test_configmap_generation_reproducible(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            self.generate(out, NAMESPACE=FIXTURE_NS)
            for name in (
                "deploy.json",
                "gitops-platform.json",
                "runtime-seed.json",
                "upgrade-code.json",
                "upgrade-db.json",
                "migration-v21.sql",
            ):
                self.assertEqual(
                    (out / name).read_text(encoding="utf-8"),
                    (fixture_dir() / name).read_text(encoding="utf-8"),
                    name,
                )
            cm = json.loads((out / "upgrade-code.json").read_text(encoding="utf-8"))
            self.assertEqual(set(cm["data"]), RUNTIME)
            for name in RUNTIME:
                self.assertEqual(
                    cm["data"][name], (ROOT / "src" / name).read_text(encoding="utf-8")
                )

    def test_built_team_modes_and_ownership(self):
        # Syntactically valid TEST ONLY digest; never use for real release.
        image = "registry.invalid/releaseguard@sha256:" + "a" * 64
        for ns in ("release-guard", "team4"):
            for mode in ("demo", "admin"):
                with (
                    self.subTest(namespace=ns, mode=mode),
                    tempfile.TemporaryDirectory() as d,
                ):
                    out = Path(d)
                    self.generate(
                        out,
                        NAMESPACE=ns,
                        RG_BUILT="1",
                        RG_IMAGE=image,
                        RG_AUTH_MODE=mode,
                    )
                    full = self.items(out / "deploy.json")
                    static = self.items(out / "gitops-platform.json")
                    seed = self.items(out / "runtime-seed.json")

                    def key(x):
                        return (
                            x["apiVersion"],
                            x["kind"],
                            x["metadata"]["namespace"],
                            x["metadata"]["name"],
                        )

                    a, b, c = map(
                        lambda items: {key(x) for x in items}, (full, static, seed)
                    )
                    self.assertEqual(len(full), 45)
                    self.assertEqual(a, b | c)
                    self.assertFalse(b & c)
                    self.assertTrue(all(x["metadata"]["namespace"] == ns for x in full))
                    self.assertFalse(any(x["kind"] == "Secret" for x in full))
                    self.assertFalse(
                        any(
                            x["kind"] == "ConfigMap"
                            and x["metadata"]["name"] == "rg-v2-code"
                            for x in full
                        )
                    )
                    self.assertFalse((out / "upgrade-code.json").exists())
                    manager = next(
                        x
                        for x in static
                        if x["kind"] == "Deployment"
                        and x["metadata"]["name"] == "rg-v2-manager"
                    )
                    self.assertEqual(
                        next(
                            e["value"]
                            for e in manager["spec"]["template"]["spec"]["containers"][
                                0
                            ]["env"]
                            if e["name"] == "RG_AUTH_MODE"
                        ),
                        mode,
                    )
                    for x in full:
                        if x["kind"] != "Deployment":
                            continue
                        spec = x["spec"]["template"]["spec"]
                        for container in spec["containers"]:
                            if container.get("command", [])[:2] != ["python3", "-u"]:
                                continue
                            self.assertEqual(container["image"], image)
                            self.assertEqual(container["command"][2], "/opt/rg/rg.py")
                            self.assertFalse(container["volumeMounts"])
                    self.assertTrue(
                        any(
                            x["metadata"]["name"] == "rg-v2-profile-development"
                            for x in seed
                        )
                    )
                    self.assertTrue(
                        any(
                            x["metadata"]["name"] == "rg-v2-app-reference"
                            for x in static
                        )
                    )

    def test_team_testbed_only_and_private_image_pull(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            image = "registry.invalid/releaseguard@sha256:" + "a" * 64
            self.generate(
                out,
                NAMESPACE="team4",
                RG_BUILT="1",
                RG_IMAGE=image,
                RG_IMAGE_PULL_SECRET="ghcr-pull",
            )
            items = self.items(out / "team-testbed.json")
            self.assertEqual(len(items), 33)
            self.assertTrue(
                all(
                    x["kind"] in ("Deployment", "Service", "NetworkPolicy")
                    for x in items
                )
            )
            self.assertTrue(all(x["metadata"]["namespace"] == "team4" for x in items))
            names = {x["metadata"]["name"] for x in items}
            self.assertFalse(
                names & {"rg-v2-manager", "rg-v2-database", "rg-v2-postgrest"}
            )
            self.assertIn("rg-v2-app-reference", names)
            for x in items:
                if (
                    x["kind"] != "Deployment"
                    or x["metadata"]["name"] == "rg-v2-customer-db"
                ):
                    continue
                self.assertEqual(
                    x["spec"]["template"]["spec"]["imagePullSecrets"],
                    [{"name": "ghcr-pull"}],
                )

    def test_docker_context_source_contract(self):
        lines = (ROOT / "Dockerfile").read_text().splitlines()
        copy = next(line for line in lines if line.startswith("COPY ")).split()
        self.assertEqual(copy[-1], "/opt/rg/")
        self.assertEqual(set(copy[1:-1]), {"src/" + x for x in RUNTIME})
        self.assertTrue(all((ROOT / name).is_file() for name in copy[1:-1]))
        self.assertEqual(
            {x for x in (ROOT / "src").iterdir() if x.is_file()},
            {ROOT / "src" / x for x in RUNTIME},
        )
        allowed = set((ROOT / ".dockerignore").read_text().splitlines())
        self.assertTrue({"!src/" + x for x in RUNTIME} <= allowed)
        self.assertTrue((ROOT / "requirements.txt").is_file())
        # The build check above validates paths, not Docker/Buildah execution.


if __name__ == "__main__":
    unittest.main()
