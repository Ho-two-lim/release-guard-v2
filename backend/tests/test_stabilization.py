"""Regression checks for Work findings; no live cluster or database required."""

from manifest_fixture import fixture_dir, FIXTURE_NS
import copy
import datetime as dt
import json
import os
import sys
import threading
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import cluster
import manager
import model
import rg
import store
import worker
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]


def rt():
    return {
        "policies": copy.deepcopy(model.DEFAULT),
        "revision": 7,
        "open_count": 301,
        "incidents": [],
        "audit": [],
        "snapshot": None,
    }


def policy_request(revision=7):
    return {
        "profile": "development",
        "allowed": ["public-web", "customer-db", "test-api"],
        "base_revision": revision,
    }


class Stabilization(unittest.TestCase):
    def setUp(self):
        self.original_dirty = worker.DIRTY
        worker.DIRTY = False

    def tearDown(self):
        worker.DIRTY = self.original_dirty

    def test_blank_or_short_secret_rejected(self):
        for value in ("", " ", "x" * 31):
            with (
                self.subTest(value=len(value)),
                patch.dict(os.environ, {"RG_TOKEN": value}),
            ):
                with self.assertRaises(RuntimeError):
                    model.require_secret("RG_TOKEN")
        with patch.dict(os.environ, {"RG_TOKEN": "x" * 32}):
            self.assertEqual(model.require_secret("RG_TOKEN"), "x" * 32)

    def test_manager_startup_fails_closed(self):
        with (
            patch.object(rg, "MODE", "manager"),
            patch.dict(
                os.environ,
                {
                    "RG_AUTH_MODE": "admin",
                    "RG_TOKEN": "",
                    "RG_PROBE_TOKEN": "p" * 64,
                    "RG_JWT_SECRET": "j" * 64,
                },
            ),
            patch.object(rg, "ThreadingHTTPServer") as srv,
        ):
            with self.assertRaises(RuntimeError):
                rg.main()
            srv.assert_not_called()

    def test_probe_startup_fails_closed(self):
        with (
            patch.object(rg, "MODE", "probe"),
            patch.dict(os.environ, {"RG_PROBE_TOKEN": ""}),
            patch.object(rg, "ThreadingHTTPServer") as srv,
        ):
            with self.assertRaises(RuntimeError):
                rg.main()
            srv.assert_not_called()

    def test_stale_draft_rejected_before_mutation(self):
        with (
            patch.object(store, "runtime", return_value=rt()),
            patch.object(store, "begin_change") as begin,
            patch.object(manager, "kapi") as kube,
        ):
            with self.assertRaises(manager.Conflict):
                manager.change("policy", policy_request(6))
            begin.assert_not_called()
            kube.assert_not_called()
            self.assertFalse(worker.DIRTY)

    def test_missing_revision_rejected(self):
        b = policy_request()
        b.pop("base_revision")
        with (
            patch.object(store, "runtime", return_value=rt()),
            patch.object(store, "begin_change") as begin,
        ):
            with self.assertRaises(ValueError):
                manager.change("policy", b)
            begin.assert_not_called()

    def test_duplicate_deploy_is_conflict_without_writes(self):
        with (
            patch.object(store, "runtime", return_value=rt()),
            patch.object(manager, "list_apps", return_value=[]),
            patch.object(manager, "kapi", return_value={}) as kube,
            patch.object(store, "begin_change") as begin,
        ):
            with self.assertRaises(manager.Conflict):
                manager.change(
                    "deploy",
                    {
                        "name": "duplicate",
                        "profile": "development",
                        "image": "demo-python",
                    },
                )
            self.assertEqual(kube.call_count, 1)
            begin.assert_not_called()
            self.assertFalse(worker.DIRTY)

    def test_api_duplicate_http_409(self):
        token = "t" * 64
        with (
            patch.dict(os.environ, {"RG_AUTH_MODE": "admin", "RG_TOKEN": token}),
            patch.object(store, "runtime", return_value=rt()),
            patch.object(manager, "list_apps", return_value=[]),
            patch.object(manager, "kapi", return_value={}),
        ):
            srv = ThreadingHTTPServer(("127.0.0.1", 0), manager.Manager)
            thread = threading.Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                request = urllib.request.Request(
                    f"http://127.0.0.1:{srv.server_port}/api/deploy",
                    data=json.dumps(
                        {
                            "name": "duplicate",
                            "profile": "development",
                            "image": "demo-python",
                        }
                    ).encode(),
                    headers={"X-RG-Token": token, "Content-Type": "application/json"},
                )
                with self.assertRaises(urllib.error.HTTPError) as e:
                    urllib.request.urlopen(request)
                self.assertEqual(e.exception.code, 409)
                body = json.load(e.exception)
                self.assertFalse(body["partial"])
                self.assertNotIn("부분 변경", body["error"])
            finally:
                srv.shutdown()
                srv.server_close()
                thread.join()

    def test_db_failure_before_write_prevents_kube_mutation(self):
        with (
            patch.object(store, "runtime", return_value=rt()),
            patch.object(manager, "own", return_value={"metadata": {}}),
            patch.object(
                store, "begin_change", side_effect=RuntimeError("database unreachable")
            ),
            patch.object(manager, "kapi") as kube,
        ):
            with self.assertRaisesRegex(RuntimeError, "database unreachable"):
                manager.change("policy", policy_request())
            kube.assert_not_called()
            self.assertFalse(worker.DIRTY)

    def test_revision_conflict_before_write_prevents_mutation(self):
        with (
            patch.object(store, "runtime", return_value=rt()),
            patch.object(manager, "own", return_value={"metadata": {}}),
            patch.object(store, "begin_change", return_value=None),
            patch.object(manager, "kapi") as kube,
        ):
            with self.assertRaises(manager.Conflict):
                manager.change("policy", policy_request())
            kube.assert_not_called()

    def test_mutation_order_and_resource_version(self):
        calls = []
        with (
            patch.object(store, "runtime", return_value=rt()),
            patch.object(
                manager, "own", return_value={"metadata": {"resourceVersion": "20"}}
            ),
            patch.object(
                store,
                "begin_change",
                side_effect=lambda *a: calls.append("invalidate") or 8,
            ),
            patch.object(
                manager, "kapi", side_effect=lambda *a: calls.append("kube") or {}
            ) as kube,
            patch.object(
                store,
                "change",
                side_effect=lambda *a, **kw: calls.append("commit") or 9,
            ),
        ):
            manager.change("policy", policy_request())
            self.assertEqual(calls, ["invalidate", "kube", "commit"])
            self.assertEqual(
                kube.call_args.args[2]["metadata"]["resourceVersion"], "20"
            )

    def test_first_write_definite_conflict_not_partial(self):
        with (
            patch.object(store, "runtime", return_value=rt()),
            patch.object(manager, "own", return_value={"metadata": {}}),
            patch.object(store, "begin_change", return_value=8),
            patch.object(
                manager, "kapi", side_effect=cluster.KubeError(409, "conflict")
            ),
            patch.object(store, "change") as commit,
        ):
            with self.assertRaises(cluster.KubeError):
                manager.change("policy", policy_request())
            commit.assert_not_called()

    def test_partial_db_failure_rechecks_actual_policy(self):
        with (
            patch.object(store, "runtime", return_value=rt()),
            patch.object(manager, "own", return_value={"metadata": {}}),
            patch.object(store, "begin_change", return_value=8),
            patch.object(manager, "kapi", return_value={}),
            patch.object(store, "change", side_effect=RuntimeError("DB response lost")),
            patch.object(
                worker,
                "actual_policies",
                return_value={
                    "development": {
                        "declared_targets": ["customer-db"],
                        "matches_expected_manifest": False,
                    }
                },
            ) as actual,
        ):
            with self.assertRaises(manager.PartialChange) as e:
                manager.change("policy", policy_request())
            self.assertIn("재조회", str(e.exception))
            self.assertIn("customer-db", str(e.exception))
            actual.assert_called_once()
            self.assertTrue(worker.DIRTY)

    def test_ambiguous_kube_timeout_is_partial(self):
        with (
            patch.object(store, "runtime", return_value=rt()),
            patch.object(manager, "own", return_value={"metadata": {}}),
            patch.object(store, "begin_change", return_value=8),
            patch.object(manager, "kapi", side_effect=TimeoutError("response lost")),
            patch.object(
                worker, "actual_policies", side_effect=TimeoutError("read failed")
            ),
        ):
            with self.assertRaises(manager.PartialChange):
                manager.change("policy", policy_request())

    def test_rollout_grace_bounded(self):
        now = dt.datetime.now(dt.timezone.utc)
        d = {
            "metadata": {
                "creationTimestamp": (now - dt.timedelta(seconds=5)).isoformat()
            },
            "spec": {"replicas": 1},
            "status": {},
        }
        self.assertTrue(cluster.rollout_pending(d, [], None))
        self.assertFalse(cluster.rollout_pending(d, [], {} or {"ready": True}))
        d["metadata"]["creationTimestamp"] = (
            now - dt.timedelta(seconds=100)
        ).isoformat()
        self.assertFalse(cluster.rollout_pending(d, [], None))
        d["metadata"]["creationTimestamp"] = now.isoformat()
        d["spec"]["replicas"] = 0
        self.assertFalse(cluster.rollout_pending(d, [], None))

    def test_rollout_unknown_not_probe_down(self):
        apps = [
            {
                "app": "demo",
                "profile": "development",
                "rollout_pending": True,
                "replicas": 1,
            }
        ]
        with patch.object(worker, "probe", return_value={}):
            result = worker.sample(apps, model.DEFAULT, {}, 7)
        self.assertTrue(
            all(
                r["verdict"] == "UNKNOWN" and r["basis"] == "ROLLOUT_PENDING"
                for r in result["rows"]
            )
        )
        self.assertEqual(
            next(e["verdict"] for e in result["evidence"] if e["kind"] == "PROBE_DOWN"),
            "UNKNOWN",
        )

    def test_explicit_stop_still_probe_down(self):
        apps = [
            {
                "app": "demo",
                "profile": "development",
                "rollout_pending": False,
                "replicas": 0,
            }
        ]
        with patch.object(worker, "probe", return_value={}):
            result = worker.sample(apps, model.DEFAULT, {}, 7)
        self.assertEqual(
            next(e["verdict"] for e in result["evidence"] if e["kind"] == "PROBE_DOWN"),
            "FAIL",
        )

    def test_uid_ip_changes_signature(self):
        a = [
            {
                "app": "demo",
                "profile": "development",
                "pod": "same",
                "pod_uid": "1",
                "ip": "10.0.0.1",
            }
        ]
        b = copy.deepcopy(a)
        b[0]["pod_uid"] = "2"
        self.assertNotEqual(worker.signature(a), worker.signature(b))
        b = copy.deepcopy(a)
        b[0]["ip"] = "10.0.0.2"
        self.assertNotEqual(worker.signature(a), worker.signature(b))

    def test_open_count_independent_of_recent_history(self):
        with patch.object(store, "runtime", return_value=rt()):
            s = worker.state()
            self.assertEqual(s["open_count"], 301)
            self.assertEqual(s["incidents"], [])
            self.assertEqual(s["config_revision"], 7)

    def test_stale_or_changed_snapshot_unknown(self):
        for age, revision, basis in [(61, 7, "STALE"), (1, 6, "CONFIG_CHANGED")]:
            with self.subTest(basis=basis):
                r = rt()
                r["snapshot"] = {
                    "checked_at": (
                        dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=age)
                    ).isoformat(),
                    "revision": revision,
                    "rows": [
                        {"verdict": "PASS", "basis": "TCP_CONNECTED", "observed": {}}
                    ],
                    "services": {"customer-db": "UP"},
                }
                with patch.object(store, "runtime", return_value=r):
                    s = worker.state()
                    self.assertEqual(s["rows"][0]["verdict"], "UNKNOWN")
                    self.assertEqual(s["rows"][0]["basis"], basis)
                    self.assertEqual(s["services"]["customer-db"], "UNKNOWN")

    def test_upgrade_manifest_only_configmaps_and_migration_job(self):
        code = json.loads(
            (fixture_dir() / "upgrade-code.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            (code["kind"], code["metadata"]["name"]), ("ConfigMap", "rg-v2-code")
        )
        for n, data in code["data"].items():
            self.assertEqual(data, (ROOT / "src" / n).read_text(encoding="utf-8"))
        items = json.loads(
            (fixture_dir() / "upgrade-db.json").read_text(encoding="utf-8")
        )["items"]
        self.assertEqual(
            [(i["kind"], i["metadata"]["name"]) for i in items],
            [("ConfigMap", "rg-v2-schema-v21"), ("Job", "rg-v2-schema-v21")],
        )
        self.assertEqual(
            items[0]["data"]["schema.sql"],
            (ROOT / "migration-v21.sql").read_text(encoding="utf-8"),
        )
        sql = items[0]["data"]["schema.sql"]
        self.assertIn("CREATE OR REPLACE FUNCTION api.begin_change", sql)
        self.assertIn("count(*) FROM rg.events WHERE closed_at IS NULL", sql)
        self.assertEqual(sql.count("now()-interval '24 hours'"), 2)
        for forbidden in (
            "DROP TABLE",
            "TRUNCATE",
            "DELETE FROM",
            "ALTER ROLE",
            "UPDATE rg.policy",
            "INSERT INTO rg.policy",
        ):
            self.assertNotIn(forbidden, sql.upper() if forbidden.isupper() else sql)
        self.assertNotIn("AUTH_PASSWORD", json.dumps(items[1]))
        self.assertIn("rg-v2-db-auth", json.dumps(items[1]))

    def test_manifest_no_runtime_spec_changes(self):
        full = json.loads((fixture_dir() / "deploy.json").read_text(encoding="utf-8"))[
            "items"
        ]
        self.assertEqual(len(full), 46)
        # No new permissions beyond original V2 design.
        role = next(i for i in full if i["kind"] == "Role")
        self.assertEqual(len(role["rules"]), 5)
        self.assertTrue(all(i["metadata"]["namespace"] == FIXTURE_NS for i in full))


if __name__ == "__main__":
    unittest.main()
