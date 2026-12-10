"""Deployment-selected access mode: demo and admin have identical API functionality.
HTTP tests use loopback + mocked mutation/DB calls; they do not change a cluster.
"""

from manifest_fixture import fixture_dir
import json
import os
import sys
import threading
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import manager
import worker
import store
import rg

ROOT = Path(__file__).resolve().parents[1]


class AccessModes(unittest.TestCase):
    def setUp(self):
        self.secret = "a" * 64
        dirty = patch.object(worker, "DIRTY", False)
        dirty.start()
        self.addCleanup(dirty.stop)
        self.env = patch.dict(
            os.environ, {"RG_TOKEN": self.secret, "RG_AUTH_MODE": "demo"}
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), manager.Manager)
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close_server)

    def close_server(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.thread.join()

    def call(self, path, token=None, body=None, extra=None):
        headers = {"Content-Type": "application/json", **(extra or {})}
        if token is not None:
            headers["X-RG-Token"] = token
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.srv.server_port}" + path,
            headers=headers,
            data=None if body is None else json.dumps(body).encode(),
        )
        try:
            with urllib.request.urlopen(req, timeout=4) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def test_health_alias_is_process_only_and_public(self):
        os.environ["RG_AUTH_MODE"] = "admin"
        with patch.object(worker, "state") as state:
            self.assertEqual(self.call("/health"), (200, {"ok": True}))
            self.assertEqual(self.call("/healthz"), (200, {"ok": True}))
            state.assert_not_called()

    def test_default_mode_all_reads_and_writes_without_token(self):
        del os.environ["RG_AUTH_MODE"]
        with (
            patch.object(worker, "state", return_value={"rows": []}),
            patch.object(store, "read", return_value=[]),
            patch.object(manager, "change", return_value={"ok": True}) as change,
        ):
            self.assertEqual(
                self.call("/api/access-mode"),
                (200, {"mode": "demo", "authentication_required": False}),
            )
            self.assertEqual(self.call("/api/state"), (200, {"rows": []}))
            for view in store.VIEWS:
                self.assertEqual(self.call("/api/" + view)[0], 200)
            for action in (
                "deploy",
                "delete",
                "profile",
                "policy",
                "repair",
                "fault",
                "scenario",
            ):
                self.assertEqual(
                    self.call("/api/" + action, body={}), (200, {"ok": True})
                )
            self.assertEqual(change.call_count, 7)

    def test_admin_all_reads_and_mutations_protected(self):
        os.environ["RG_AUTH_MODE"] = "admin"
        with (
            patch.object(worker, "state", return_value={"rows": []}) as state,
            patch.object(store, "read", return_value=[]) as read,
            patch.object(manager, "change", return_value={"ok": True}) as change,
        ):
            self.assertEqual(
                self.call("/api/access-mode"),
                (200, {"mode": "admin", "authentication_required": True}),
            )
            for token in (None, "wrong", "é"):
                self.assertEqual(self.call("/api/state", token)[0], 401)
                for view in store.VIEWS:
                    self.assertEqual(self.call("/api/" + view, token)[0], 401)
                for action in (
                    "deploy",
                    "delete",
                    "profile",
                    "policy",
                    "repair",
                    "fault",
                    "scenario",
                ):
                    self.assertEqual(
                        self.call(
                            "/api/" + action,
                            token,
                            body={"mode": "demo"},
                            extra={"X-RG-Auth-Mode": "demo"},
                        )[0],
                        401,
                    )
            state.assert_not_called()
            read.assert_not_called()
            change.assert_not_called()
            self.assertEqual(self.call("/api/state", self.secret)[0], 200)
            for view in store.VIEWS:
                self.assertEqual(self.call("/api/" + view, self.secret)[0], 200)
            for action in (
                "deploy",
                "delete",
                "profile",
                "policy",
                "repair",
                "fault",
                "scenario",
            ):
                self.assertEqual(
                    self.call("/api/" + action, self.secret, body={})[0], 200
                )
            self.assertEqual(change.call_count, 7)

    def test_html_reflects_server_mode_without_exposing_token(self):
        for mode in ("demo", "admin"):
            os.environ["RG_AUTH_MODE"] = mode
            with urllib.request.urlopen(
                f"http://127.0.0.1:{self.srv.server_port}/?mode=demo"
            ) as r:
                html = r.read().decode()
                self.assertIn("const accessMode='" + mode + "'", html)
                self.assertNotIn(self.secret, html)
                self.assertNotIn("__RG_AUTH_MODE__", html)
                self.assertEqual(r.headers["Cache-Control"], "no-store")

    def test_demo_ignores_missing_manager_token_but_needs_internal_secrets(self):
        with (
            patch.object(rg, "MODE", "manager"),
            patch.dict(
                os.environ,
                {
                    "RG_AUTH_MODE": "demo",
                    "RG_TOKEN": "",
                    "RG_PROBE_TOKEN": "p" * 64,
                    "RG_JWT_SECRET": "j" * 64,
                },
            ),
            patch.object(rg, "ThreadingHTTPServer") as srv,
            patch.object(rg.threading, "Thread"),
        ):
            rg.main()
            srv.assert_called_once()
        with (
            patch.object(rg, "MODE", "manager"),
            patch.dict(
                os.environ,
                {
                    "RG_AUTH_MODE": "demo",
                    "RG_TOKEN": "",
                    "RG_PROBE_TOKEN": "",
                    "RG_JWT_SECRET": "j" * 64,
                },
            ),
            patch.object(rg, "ThreadingHTTPServer") as srv,
        ):
            with self.assertRaises(RuntimeError):
                rg.main()
            srv.assert_not_called()

    def test_unknown_mode_fails_startup(self):
        with (
            patch.object(rg, "MODE", "manager"),
            patch.dict(os.environ, {"RG_AUTH_MODE": "unexpected"}),
            patch.object(rg, "ThreadingHTTPServer") as srv,
        ):
            with self.assertRaisesRegex(RuntimeError, "RG_AUTH_MODE"):
                rg.main()
            srv.assert_not_called()

    def test_generated_personal_manager_demo_contract(self):
        items = json.loads((fixture_dir() / "deploy.json").read_text(encoding="utf-8"))[
            "items"
        ]
        d = next(
            x
            for x in items
            if x["kind"] == "Deployment" and x["metadata"]["name"] == "rg-v2-manager"
        )
        env = {
            e["name"]: e for e in d["spec"]["template"]["spec"]["containers"][0]["env"]
        }
        self.assertEqual(env["RG_AUTH_MODE"]["value"], "demo")
        self.assertEqual(
            env["RG_TOKEN"]["valueFrom"]["secretKeyRef"],
            {"name": "rg-v2-auth", "key": "token"},
        )
        self.assertEqual(
            env["RG_PROBE_TOKEN"]["valueFrom"]["secretKeyRef"]["name"],
            "rg-v2-probe-auth",
        )
        self.assertEqual(
            env["RG_JWT_SECRET"]["valueFrom"]["secretKeyRef"]["name"], "rg-v2-jwt-auth"
        )
        self.assertTrue(d["spec"]["template"]["spec"]["automountServiceAccountToken"])


if __name__ == "__main__":
    unittest.main()
