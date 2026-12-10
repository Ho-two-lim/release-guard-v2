import concurrent.futures as cf
import datetime as dt
import json
import os
import time
import urllib.request
import uuid
from model import LOCK, PREFIX, TARGETS, now, policy
from cluster import KubeError, list_apps, own
from probe import healthy, judge
import store

# Local dirty flag prevents presenting pre-change results as current even if DB write fails.
DIRTY = True
LAST_ERROR = None


def probe(app):
    if not app.get("ip"):
        return {}
    try:
        req = urllib.request.Request(
            "http://" + app["ip"] + ":9090/check",
            headers={"X-RG-Probe": os.environ["RG_PROBE_TOKEN"]},
        )
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            req, timeout=9
        ) as r:
            return json.load(r)
    except Exception:
        return {}


def actual_policies(expected):
    out = {}
    for p, allowed in expected.items():
        try:
            obj = own("networkpolicies", PREFIX + "profile-" + p)
            spec = obj["spec"]
            found = []
            for rule in spec.get("egress", []):
                for peer in rule.get("to", []):
                    target = (
                        peer.get("podSelector", {})
                        .get("matchLabels", {})
                        .get("rg-target")
                    )
                    if target in TARGETS:
                        found.append(target)
            out[p] = {
                "declared_targets": sorted(set(found)),
                "matches_expected_manifest": spec == policy(p, allowed)["spec"],
                "generation": obj["metadata"].get("generation"),
                "resource_version": obj["metadata"]["resourceVersion"],
                "spec": spec,
            }
        except KubeError as e:
            if e.code != 404:
                raise
            out[p] = {
                "declared_targets": [],
                "matches_expected_manifest": False,
                "generation": None,
                "resource_version": None,
                "missing": True,
            }
    return out


def reference_health(a, b, t):
    x, y = a.get(t, {}), b.get(t, {})
    if healthy(x) and healthy(y):
        return "UP"
    if healthy(x) or healthy(y):
        return "UNKNOWN"
    if (
        healthy(a.get("control", {}))
        and healthy(b.get("control", {}))
        and x.get("dns_ok") is True
        and y.get("dns_ok") is True
        and x.get("tcp_connected") is not None
        and y.get("tcp_connected") is not None
    ):
        return "DOWN"
    return "UNKNOWN"


def ev(app, profile, target, kind, verdict):
    return dict(app=app, profile=profile, target=target, kind=kind, verdict=verdict)


def sample(apps, exp, actual, revision):
    ref = next((a for a in apps if a["app"] == "reference"), {})
    ref_before = probe(ref)
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        results = dict(zip([a["app"] for a in apps], pool.map(probe, apps)))
    ref_after = probe(ref)
    reference = {
        t: {
            "tcp_connected": all(
                x.get(t, {}).get("tcp_connected") is True
                for x in (ref_before, ref_after)
            )
        }
        for t in TARGETS
    }
    services = {t: reference_health(ref_before, ref_after, t) for t in TARGETS}
    rows = []
    evidence = []
    for a in apps:
        rr = results[a["app"]]
        allowed = exp[a["profile"]]
        a["probe_ok"] = bool(rr)
        a["baseline_ok"] = healthy(rr.get("control", {})) if rr else None
        evidence.append(
            ev(
                a["app"],
                a["profile"],
                "*",
                "PROBE_DOWN",
                "PASS" if rr else "UNKNOWN" if a.get("rollout_pending") else "FAIL",
            )
        )
        for t in TARGETS:
            r = rr.get(t, {})
            verdict, basis = judge(t in allowed, r, rr.get("control", {}), reference[t])
            basis = "ROLLOUT_PENDING" if not rr and a.get("rollout_pending") else basis
            r = {
                **r,
                "probe_ok": bool(rr),
                "control_ok": healthy(rr.get("control", {})) if rr else None,
                "reference_before_tcp": ref_before.get(t, {}).get("tcp_connected"),
                "reference_after_tcp": ref_after.get(t, {}).get("tcp_connected"),
            }
            rows.append(
                {
                    "app": a["app"],
                    "profile": a["profile"],
                    "target": t,
                    "expected": "ALLOW" if t in allowed else "DENY",
                    "verdict": verdict,
                    "basis": basis,
                    "observed": r,
                }
            )
            kind = "EXPECTED_ACCESS_FAILED" if t in allowed else "UNAUTHORIZED_ACCESS"
            evidence.append(ev(a["app"], a["profile"], t, kind, verdict))
    for t, h in services.items():
        evidence.append(
            ev(
                "reference",
                "monitoring",
                t,
                "SERVICE_DOWN",
                {"UP": "PASS", "DOWN": "FAIL", "UNKNOWN": "UNKNOWN"}[h],
            )
        )
    return {
        "round_id": str(uuid.uuid4()),
        "checked_at": now(),
        "revision": revision,
        "apps": apps,
        "rows": rows,
        "services": services,
        "actual_policies": actual,
        "evidence": evidence,
    }


def signature(xs):
    return [
        (
            x["app"],
            x["profile"],
            x.get("pod"),
            x.get("pod_uid"),
            x.get("ip"),
            x.get("replicas"),
            x.get("deployment_generation"),
            x.get("rollout_pending"),
        )
        for x in xs
    ]


def worker():
    global DIRTY, LAST_ERROR
    while True:
        try:
            with LOCK:
                rt = store.runtime()
                exp = rt["policies"]
                revision = rt["revision"]
                apps = list_apps()
                before = actual_policies(exp)
            payload = sample(apps, exp, before, revision)
            with LOCK:
                after = actual_policies(exp)
                if before != after or signature(apps) != signature(list_apps()):
                    DIRTY = True
                    print(
                        "discarded round: managed policy or app identity changed",
                        flush=True,
                    )
                    continue
                if store.commit(payload, revision):
                    DIRTY = False
                    LAST_ERROR = None
                else:
                    DIRTY = True
                    print("discarded round: revision changed", flush=True)
        except Exception as e:
            LAST_ERROR = str(e)
            print("worker:", repr(e), flush=True)
        time.sleep(5)


def state():
    rt = store.runtime()
    s = rt["snapshot"] or {
        "apps": [],
        "rows": [],
        "services": {},
        "checked_at": None,
        "actual_policies": {},
    }
    fresh = (
        s["checked_at"]
        and (
            dt.datetime.now(dt.timezone.utc)
            - dt.datetime.fromisoformat(s["checked_at"])
        ).total_seconds()
        <= 60
    )
    pending = DIRTY or s.get("revision") != rt["revision"]
    if not fresh or pending:
        for r in s["rows"]:
            r.update(verdict="UNKNOWN", basis="CONFIG_CHANGED" if pending else "STALE")
        s["services"] = {k: "UNKNOWN" for k in s["services"]}
    else:
        for r in s["rows"]:
            sampled = r["observed"].get("checked_at")
            if (
                sampled
                and (
                    dt.datetime.now(dt.timezone.utc)
                    - dt.datetime.fromisoformat(sampled)
                ).total_seconds()
                > 60
            ):
                r.update(verdict="UNKNOWN", basis="STALE_SAMPLE")
    s.update(
        incidents=rt["incidents"],
        open_count=rt["open_count"],
        audit=rt["audit"],
        policies=rt["policies"],
        config_revision=rt["revision"],
        pending=bool(pending),
        fresh=bool(fresh),
        worker_error=LAST_ERROR,
    )
    return s
