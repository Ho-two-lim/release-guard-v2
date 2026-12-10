import json
import os
import ssl
import urllib.request
import urllib.error
from model import LABEL, NS, ROLLOUT_GRACE


class KubeError(RuntimeError):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def kapi(path, method="GET", body=None):
    base = "/var/run/secrets/kubernetes.io/serviceaccount/"
    with open(base + "token") as f:
        token = f.read().strip()
    host = os.environ["KUBERNETES_SERVICE_HOST"]
    port = os.environ.get("KUBERNETES_SERVICE_PORT", "443")
    req = urllib.request.Request(
        "https://" + host + ":" + port + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/merge-patch+json"
            if method == "PATCH"
            else "application/json",
        },
    )
    try:
        with urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(
                context=ssl.create_default_context(cafile=base + "ca.crt")
            ),
        ).open(req, timeout=8) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        msg = e.read().decode()
        raise KubeError(e.code, f"Kubernetes {e.code}: {msg[:500]}") from e


def path(kind, name=""):
    base = {
        "deployments": "/apis/apps/v1",
        "networkpolicies": "/apis/networking.k8s.io/v1",
        "pods": "/api/v1",
        "services": "/api/v1",
    }[kind]
    return f"{base}/namespaces/{NS}/{kind}" + ("/" + name if name else "")


def own(kind, name):
    o = kapi(path(kind, name))
    if o["metadata"].get("labels", {}).get("app.kubernetes.io/part-of") != LABEL:
        raise ValueError("not managed by this prototype")
    return o


def rollout_pending(d, pods, ready):
    if ready or d["spec"].get("replicas", 1) == 0:
        return False
    status = d.get("status", {})
    meta = d["metadata"]
    progressing = next(
        (c for c in status.get("conditions", []) if c.get("type") == "Progressing"), {}
    )
    if progressing.get("reason") == "ProgressDeadlineExceeded":
        return False
    times = [meta.get("creationTimestamp"), progressing.get("lastUpdateTime")] + [
        p["metadata"].get("creationTimestamp") for p in pods
    ]
    # A bounded timestamp covers the interval before a new Pod appears.
    times += [
        meta.get("annotations", {}).get("releaseguard.io/rollout-at"),
        d.get("spec", {})
        .get("template", {})
        .get("metadata", {})
        .get("annotations", {})
        .get("kubectl.kubernetes.io/restartedAt"),
    ]
    import datetime as dt

    for t in times:
        if not t:
            continue
        try:
            age = (
                dt.datetime.now(dt.timezone.utc)
                - dt.datetime.fromisoformat(t.replace("Z", "+00:00"))
            ).total_seconds()
            if 0 <= age <= ROLLOUT_GRACE:
                return True
        except (TypeError, ValueError):
            pass
    return False


def list_apps():
    ds = kapi(
        path("deployments") + "?labelSelector=app.kubernetes.io%2Fpart-of%3D" + LABEL
    )["items"]
    ps = kapi(path("pods") + "?labelSelector=app.kubernetes.io%2Fpart-of%3D" + LABEL)[
        "items"
    ]
    out = []
    for d in ds:
        lab = d["metadata"].get("labels", {})
        app = lab.get("rg-app")
        if not app:
            continue
        pods = [
            p
            for p in ps
            if p["metadata"].get("labels", {}).get("rg-instance")
            == d["metadata"]["name"]
            and not p["metadata"].get("deletionTimestamp")
        ]
        # rollout: avoid using older profile pods; if ambiguous report UNKNOWN
        ready = [
            p
            for p in pods
            if p["metadata"]["labels"].get("rg-profile") == lab["rg-profile"]
            and p["status"].get("phase") == "Running"
            and any(
                x.get("type") == "Ready" and x.get("status") == "True"
                for x in p["status"].get("conditions", [])
            )
        ]
        p = ready[0] if len(ready) == 1 and len(pods) == 1 else None
        out.append(
            {
                "app": app,
                "profile": lab["rg-profile"],
                "pod": p["metadata"]["name"] if p else None,
                "ip": p["status"].get("podIP") if p else None,
                "ready": bool(p),
                "pod_uid": p["metadata"].get("uid") if p else None,
                "rollout_pending": rollout_pending(d, pods, p),
                "deployment_generation": d["metadata"].get("generation"),
                "replicas": d["spec"].get("replicas", 1),
                "actual_profile": p["metadata"]["labels"].get("rg-profile")
                if p
                else None,
                "service": d["metadata"]["name"],
                "image": d["metadata"]
                .get("annotations", {})
                .get("releaseguard.io/image", "demo-python"),
            }
        )
    return sorted(out, key=lambda x: x["app"])
