import datetime as dt
import os
import threading

# Team default follows docs/development-guide.md; generated workloads always set NAMESPACE explicitly.
NS = os.getenv("NAMESPACE", "release-guard")
BASE_IMAGE = "registry.access.redhat.com/ubi9/python-312:latest"
IMAGE = os.getenv("RG_IMAGE", BASE_IMAGE)
BUILT = os.getenv("RG_BUILT", "0") == "1"
CODE_DIR = "/opt/rg" if BUILT else "/rg"
PREFIX = os.getenv("RG_PREFIX", "rg-v2-")
LABEL = os.getenv("RG_LABEL", "releaseguard-v2")
TARGETS = {
    "public-web": 8080,
    "partner-api": 8080,
    "document-service": 8080,
    "customer-api": 8080,
    "customer-db": 5432,
    "test-api": 8080,
}
DEFAULT = {
    "public": ["public-web"],
    "partner": ["public-web", "partner-api"],
    "internal": ["public-web", "document-service", "customer-api"],
    "privileged": ["public-web", "document-service", "customer-api", "customer-db"],
    "development": ["public-web", "test-api"],
    "monitoring": list(TARGETS),
}
IMAGES = {"demo-python": IMAGE, "nginx": "nginxinc/nginx-unprivileged:stable-alpine"}
MODE = os.getenv("MODE", "manager")
ROOT = os.path.dirname(__file__)
LOCK = threading.RLock()
ROLLOUT_GRACE = 90


def require_secret(name):
    value = os.getenv(name, "")
    if len(value.strip()) < 32:
        raise RuntimeError(name + " must contain at least 32 characters")
    return value


def secret_env(name, secret, key):
    return {"name": name, "valueFrom": {"secretKeyRef": {"name": secret, "key": key}}}


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def labels(**kw):
    return {"app.kubernetes.io/part-of": LABEL, **kw}


def meta(name, lab=None):
    return {"name": name, "namespace": NS, "labels": lab or labels()}


def resources():
    return {
        "requests": {"cpu": "15m", "memory": "64Mi"},
        "limits": {"cpu": "200m", "memory": "192Mi"},
    }


def pycontainer(name, mode, port, extra=None):
    return {
        "name": name,
        "image": IMAGE,
        "command": ["python3", "-u", CODE_DIR + "/rg.py"],
        "env": [
            {"name": "MODE", "value": mode},
            {"name": "NAMESPACE", "value": NS},
            {"name": "RG_PREFIX", "value": PREFIX},
            {"name": "RG_LABEL", "value": LABEL},
            {"name": "RG_IMAGE", "value": IMAGE},
            {"name": "RG_BUILT", "value": "1" if BUILT else "0"},
        ]
        + (extra or []),
        "ports": [{"containerPort": port}],
        "resources": resources(),
        "volumeMounts": []
        if BUILT
        else [{"name": "code", "mountPath": "/rg", "readOnly": True}],
        "securityContext": {
            "allowPrivilegeEscalation": False,
            "capabilities": {"drop": ["ALL"]},
            "runAsNonRoot": True,
            "seccompProfile": {"type": "RuntimeDefault"},
        },
    }


def podspec(containers):
    spec = {
        "automountServiceAccountToken": False,
        "dnsConfig": {
            "options": [
                {"name": "ndots", "value": "1"},
                {"name": "timeout", "value": "2"},
                {"name": "attempts", "value": "1"},
            ]
        },
        "containers": containers,
        "volumes": []
        if BUILT
        else [{"name": "code", "configMap": {"name": PREFIX + "code"}}],
    }
    pull_secret = os.getenv("RG_IMAGE_PULL_SECRET", "").strip()
    if BUILT and pull_secret:
        spec["imagePullSecrets"] = [{"name": pull_secret}]
    return spec


def deployment(name, lab, spec):
    return {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": meta(name, lab),
        "spec": {
            "replicas": 1,
            "selector": {"matchLabels": {"rg-instance": name}},
            "template": {"metadata": {"labels": lab}, "spec": spec},
        },
    }


def service(name, port):
    return {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": meta(name),
        "spec": {
            "selector": {"rg-instance": name},
            "ports": [{"port": port, "targetPort": port}],
        },
    }


def policy(profile, allowed, name=None):
    rules = [
        {
            "to": [
                {
                    "namespaceSelector": {
                        "matchLabels": {"kubernetes.io/metadata.name": "openshift-dns"}
                    }
                }
            ],
            "ports": [
                {"protocol": p, "port": n} for p in ("UDP", "TCP") for n in (53, 5353)
            ],
        }
    ]
    for target in ["control"] + [t for t in TARGETS if t in allowed]:
        rules.append(
            {
                "to": [
                    {"podSelector": {"matchLabels": labels(**{"rg-target": target})}}
                ],
                "ports": [{"protocol": "TCP", "port": TARGETS.get(target, 8080)}],
            }
        )
    return {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": meta(name or PREFIX + "profile-" + profile),
        "spec": {
            "podSelector": {
                "matchLabels": labels(**{"rg-managed": "true", "rg-profile": profile})
            },
            "policyTypes": ["Egress"],
            "egress": rules,
        },
    }


def default_deny():
    return {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": meta(PREFIX + "default-deny"),
        "spec": {
            "podSelector": {"matchLabels": labels(**{"rg-managed": "true"})},
            "policyTypes": ["Egress"],
            "egress": [],
        },
    }


def app_objects(name, profile, image):
    full = PREFIX + "app-" + name
    lab = labels(
        **{
            "rg-instance": full,
            "rg-managed": "true",
            "rg-profile": profile,
            "rg-app": name,
        }
    )
    if image == "demo-python":
        app = pycontainer(
            "application", "target", 8080, [{"name": "TARGET", "value": name}]
        )
    else:
        app = pycontainer("application", "target", 8080)
        app["image"] = IMAGES[image]
        app.pop("command")
        app.pop("env")
        app.pop("volumeMounts")
    probe = pycontainer(
        "probe",
        "probe",
        9090,
        [secret_env("RG_PROBE_TOKEN", PREFIX + "probe-auth", "token")],
    )
    probe["readinessProbe"] = {
        "httpGet": {"path": "/health", "port": 9090},
        "periodSeconds": 5,
    }
    app["readinessProbe"] = {"tcpSocket": {"port": 8080}, "periodSeconds": 5}
    d = deployment(full, lab, podspec([app, probe]))
    d["metadata"]["annotations"] = {"releaseguard.io/image": image}
    return d, service(full, 8080)
