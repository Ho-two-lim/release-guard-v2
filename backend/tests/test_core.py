from manifest_fixture import fixture_dir, FIXTURE_NS
import os
import sys
import unittest
import json
import threading
import urllib.request
import urllib.error
import base64
import hmac
import hashlib
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import model
import probe
import worker
import manager
import store
from http.server import ThreadingHTTPServer


def good(target="control", status=200):
    return {
        "target": target,
        "dns_ok": True,
        "tcp_connected": True,
        "identity_ok": True,
        "http_status": status,
        "checked_at": model.now(),
        "response_ms": 1,
    }


def blocked(target="customer-api"):
    return {
        "target": target,
        "dns_ok": True,
        "tcp_connected": False,
        "checked_at": model.now(),
    }


class Core(unittest.TestCase):
    def test_policy_verdict(self):
        for expected, observed, base, ref, want in [
            (True, good(), good(), good(), "PASS"),
            (False, good(status=403), {}, {}, "FAIL"),
            (False, good(status=500), good(), good(), "FAIL"),
            (False, blocked(), good(), good(), "PASS"),
            (True, blocked(), good(), good(), "FAIL"),
            (False, blocked(), good(), blocked(), "UNKNOWN"),
            (False, {"dns_ok": False}, good(), good(), "UNKNOWN"),
            (False, blocked(), {}, good(), "UNKNOWN"),
            (True, {}, good(), good(), "UNKNOWN"),
        ]:
            with self.subTest(expected=expected, observed=observed):
                self.assertEqual(probe.judge(expected, observed, base, ref)[0], want)

    def test_http_health_separate(self):
        self.assertFalse(probe.healthy(good("customer-api", 500)))
        self.assertEqual(
            probe.judge(True, good("customer-api", 500), good(), good())[0], "PASS"
        )

    def test_reference_health(self):
        a = {"control": good(), "customer-api": good("customer-api")}
        b = {"control": good(), "customer-api": blocked()}
        self.assertEqual(worker.reference_health(a, b, "customer-api"), "UNKNOWN")
        self.assertEqual(worker.reference_health(b, b, "customer-api"), "DOWN")
        self.assertEqual(worker.reference_health(a, a, "customer-api"), "UP")

    def test_policy_selectors(self):
        d, s = model.app_objects("debug-service", "development", "demo-python")
        pol = model.policy("development", model.DEFAULT["development"])
        lab = d["spec"]["template"]["metadata"]["labels"]
        self.assertTrue(
            all(
                lab[k] == v
                for k, v in pol["spec"]["podSelector"]["matchLabels"].items()
            )
        )
        self.assertEqual(len(d["spec"]["template"]["spec"]["containers"]), 2)
        self.assertFalse(d["spec"]["template"]["spec"]["automountServiceAccountToken"])
        self.assertNotIn("customer-db", json.dumps(pol))
        self.assertEqual(s["spec"]["selector"]["rg-instance"], lab["rg-instance"])

    def test_profile_patch(self):
        obj = {"metadata": {"labels": {"rg-profile": "development"}}}
        with (
            patch.object(
                store,
                "runtime",
                return_value={"policies": model.DEFAULT, "revision": 7},
            ),
            patch.object(manager, "own", return_value=obj),
            patch.object(manager, "kapi") as k,
            patch.object(store, "begin_change", return_value=8),
            patch.object(store, "change") as change,
        ):
            manager.change(
                "profile", {"name": "debug-service", "profile": "privileged"}
            )
            call = k.call_args.args
            self.assertEqual(call[1], "PATCH")
            self.assertEqual(call[2]["metadata"]["labels"]["rg-profile"], "privileged")
            self.assertEqual(
                call[2]["spec"]["template"]["metadata"]["labels"]["rg-profile"],
                "privileged",
            )
            self.assertEqual(change.call_args.kwargs["close_reason"], "PROFILE_CHANGED")

    def test_fault_preserves_expected(self):
        with (
            patch.object(
                store,
                "runtime",
                return_value={"policies": model.DEFAULT, "revision": 7},
            ),
            patch.object(manager, "patch_policy") as pp,
            patch.object(store, "change") as c,
        ):
            manager.change(
                "fault",
                {"profile": "development", "target": "customer-db", "how": "open"},
            )
            self.assertIn("customer-db", pp.call_args.args[1])
            self.assertNotIn("profile", c.call_args.kwargs)
            self.assertNotIn("customer-db", model.DEFAULT["development"])

    def test_approved_policy_changes_expected(self):
        with (
            patch.object(
                store,
                "runtime",
                return_value={"policies": model.DEFAULT, "revision": 7},
            ),
            patch.object(manager, "patch_policy"),
            patch.object(store, "change") as c,
        ):
            manager.change(
                "policy",
                {
                    "profile": "development",
                    "allowed": ["public-web", "customer-db"],
                    "base_revision": 7,
                },
            )
            self.assertEqual(c.call_args.kwargs["profile"], "development")
            self.assertIn("customer-db", c.call_args.kwargs["allowed"])

    def test_reference_reserved(self):
        with patch.object(
            store, "runtime", return_value={"policies": model.DEFAULT, "revision": 7}
        ):
            with self.assertRaises(ValueError):
                manager.change("delete", {"name": "reference"})
            with self.assertRaises(ValueError):
                manager.change("policy", {"profile": "monitoring", "allowed": []})

    def test_jwt(self):
        with patch.dict(os.environ, {"RG_JWT_SECRET": "x" * 64}):
            a, b, c = store.jwt("rg_reader").split(".")
            expected = store.b64(
                hmac.new(b"x" * 64, (a + "." + b).encode(), hashlib.sha256).digest()
            )
            self.assertEqual(expected, c)
            self.assertEqual(
                json.loads(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)))["role"],
                "rg_reader",
            )

    def test_sample_fault(self):
        apps = [
            {"app": "reference", "profile": "monitoring", "ip": "127.0.0.1"},
            {"app": "debug-service", "profile": "development", "ip": "127.0.0.2"},
        ]

        def fake(a):
            return {
                "control": good(),
                **{
                    t: good(t)
                    if t in model.DEFAULT[a["profile"]] or t == "customer-db"
                    else blocked(t)
                    for t in model.TARGETS
                },
            }

        with patch.object(worker, "probe", side_effect=fake):
            s = worker.sample(apps, model.DEFAULT, {}, 1)
            self.assertEqual(len(s["rows"]), 12)
            self.assertEqual(
                [(r["app"], r["target"]) for r in s["rows"] if r["verdict"] == "FAIL"],
                [("debug-service", "customer-db")],
            )

    def test_http_root_query_and_auth(self):
        with (
            patch.dict(
                os.environ, {"RG_AUTH_MODE": "admin", "RG_TOKEN": "private" * 8}
            ),
            patch.object(worker, "state", return_value={"ok": True}),
        ):
            srv = ThreadingHTTPServer(("127.0.0.1", 0), manager.Manager)
            thread = threading.Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            url = f"http://127.0.0.1:{srv.server_port}"
            try:
                with urllib.request.urlopen(url + "/?utm_source=chatgpt.com") as r:
                    self.assertIn(b"ReleaseGuard V2", r.read())
                with self.assertRaises(urllib.error.HTTPError) as e:
                    urllib.request.urlopen(url + "/api/state")
                self.assertEqual(e.exception.code, 401)
                with urllib.request.urlopen(
                    urllib.request.Request(
                        url + "/api/state", headers={"X-RG-Token": "private" * 8}
                    )
                ) as r:
                    self.assertEqual(json.load(r), {"ok": True})
            finally:
                srv.shutdown()
                srv.server_close()
                thread.join()

    def test_manifest(self):
        items = json.loads((fixture_dir() / "deploy.json").read_text(encoding="utf-8"))[
            "items"
        ]
        seen = set()
        for o in items:
            k = (o["kind"], o["metadata"]["name"])
            self.assertNotIn(k, seen)
            seen.add(k)
            self.assertTrue(k[1].startswith("rg-v2-"))
            self.assertEqual(o["metadata"]["namespace"], FIXTURE_NS)
            self.assertEqual(
                o["metadata"]["labels"]["app.kubernetes.io/part-of"], "releaseguard-v2"
            )
            self.assertNotIn(
                o["kind"],
                ("Route", "ClusterRole", "ClusterRoleBinding", "Namespace", "Secret"),
            )
            if o["kind"] == "NetworkPolicy":
                self.assertEqual(o["spec"]["policyTypes"], ["Egress"])
                self.assertEqual(
                    o["spec"]["podSelector"]["matchLabels"]["rg-managed"], "true"
                )
        self.assertIn(("PersistentVolumeClaim", "rg-v2-data"), seen)
        self.assertIn(("Job", "rg-v2-schema"), seen)
        self.assertIn(("Deployment", "rg-v2-postgrest"), seen)


if __name__ == "__main__":
    unittest.main()
