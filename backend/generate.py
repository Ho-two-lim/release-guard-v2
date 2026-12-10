"""Generate self-contained OpenShift List; use RG_BUILT=1 RG_IMAGE=<registry digest> for CI."""

import argparse
import copy
import json
import pathlib
import os
from src import model as m

ROOT = pathlib.Path(__file__).resolve().parent
SRC = ROOT / "src"
# Keep repository source layout separate from the flat runtime paths (/rg, /opt/rg).
# All eight source files are embedded/copied under their original basename.
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--output-dir",
    type=pathlib.Path,
    default=ROOT / "build" / "manifests",
    help="Manifest output directory (default: build/manifests); use a fresh folder for each release",
)
OUT = parser.parse_args().output_dir.resolve()
OUT.mkdir(parents=True, exist_ok=True)
PG = os.getenv("RG_PG_IMAGE", "quay.io/sclorg/postgresql-16-c9s:latest")
PGRST = os.getenv("RG_POSTGREST_IMAGE", "postgrest/postgrest:v12.2.3")
P = m.PREFIX
objs = []


def add(o):
    objs.append(o)


def resource(api, kind, name, **kw):
    return dict(apiVersion=api, kind=kind, metadata=m.meta(name), **kw)


def env(name, value):
    return {"name": name, "value": value}


def sec(name, suffix, key):
    return m.secret_env(name, P + suffix, key)


def harden():
    return {
        "allowPrivilegeEscalation": False,
        "capabilities": {"drop": ["ALL"]},
        "runAsNonRoot": True,
        "seccompProfile": {"type": "RuntimeDefault"},
    }


def res(cpu, mem, limitcpu, limitmem):
    return {
        "requests": {"cpu": cpu, "memory": mem},
        "limits": {"cpu": limitcpu, "memory": limitmem},
    }


def bare(containers, volumes=None):
    return {
        "automountServiceAccountToken": False,
        "containers": containers,
        "volumes": volumes or [],
    }


def deploy(name, container, spec=None, lab=None, recreate=False):
    d = m.deployment(
        P + name,
        lab or m.labels(**{"rg-instance": P + name}),
        spec or bare([container]),
    )
    if recreate:
        d["spec"]["strategy"] = {"type": "Recreate"}
    add(d)


def database(name, secret, storage, lab):
    c = {
        "name": "postgres",
        "image": PG,
        "ports": [{"containerPort": 5432}],
        "env": [
            env("POSTGRESQL_USER", "rg_owner" if name == "database" else "customer"),
            env(
                "POSTGRESQL_DATABASE",
                "releaseguard" if name == "database" else "customer",
            ),
            sec("POSTGRESQL_PASSWORD", secret, "password"),
        ],
        "resources": res("100m", "192Mi", "500m", "512Mi"),
        "securityContext": harden(),
        "volumeMounts": [{"name": "data", "mountPath": "/var/lib/pgsql/data"}],
        "readinessProbe": {"tcpSocket": {"port": 5432}, "periodSeconds": 5},
    }
    if name == "database":
        c["env"].append(sec("POSTGRESQL_ADMIN_PASSWORD", secret, "admin"))
    deploy(name, c, bare([c], [{"name": "data", **storage}]), lab, recreate=True)
    add(m.service(P + name, 5432))


if not m.BUILT:
    add(
        resource(
            "v1",
            "ConfigMap",
            P + "code",
            data={
                n: (SRC / n).read_text(encoding="utf-8")
                for n in [
                    "rg.py",
                    "model.py",
                    "cluster.py",
                    "probe.py",
                    "store.py",
                    "worker.py",
                    "manager.py",
                    "index.html",
                ]
            },
        )
    )
add(
    resource(
        "v1",
        "ConfigMap",
        P + "schema",
        data={"schema.sql": (ROOT / "schema.sql").read_text(encoding="utf-8")},
    )
)
add(resource("v1", "ServiceAccount", P + "manager"))
add(
    resource(
        "rbac.authorization.k8s.io/v1",
        "Role",
        P + "manager",
        rules=[
            {
                "apiGroups": ["apps"],
                "resources": ["deployments"],
                "verbs": ["get", "list", "create", "delete", "patch"],
            },
            {
                "apiGroups": [""],
                "resources": ["services"],
                "verbs": ["get", "create", "delete"],
            },
            {"apiGroups": [""], "resources": ["pods"], "verbs": ["get", "list"]},
            {
                "apiGroups": ["networking.k8s.io"],
                "resources": ["networkpolicies"],
                "resourceNames": [P + "profile-" + p for p in m.DEFAULT],
                "verbs": ["get"],
            },
            {
                "apiGroups": ["networking.k8s.io"],
                "resources": ["networkpolicies"],
                "resourceNames": [
                    P + "profile-" + p for p in m.DEFAULT if p != "monitoring"
                ],
                "verbs": ["patch"],
            },
        ],
    )
)
add(
    resource(
        "rbac.authorization.k8s.io/v1",
        "RoleBinding",
        P + "manager",
        roleRef={
            "apiGroup": "rbac.authorization.k8s.io",
            "kind": "Role",
            "name": P + "manager",
        },
        subjects=[{"kind": "ServiceAccount", "name": P + "manager", "namespace": m.NS}],
    )
)
add(m.default_deny())
for p, a in m.DEFAULT.items():
    add(m.policy(p, a))
# No changes to Sandbox-managed policies. Egress of V2 managed apps only.
for t, port in {"control": 8080, **m.TARGETS}.items():
    name = P + t
    lab = m.labels(**{"rg-instance": name, "rg-target": t})
    if t == "customer-db":
        database(t, "customer-auth", {"emptyDir": {}}, lab)
        continue
    c = m.pycontainer("target", "target", port, [env("TARGET", t)])
    c["readinessProbe"] = {"tcpSocket": {"port": 8080}, "periodSeconds": 5}
    deploy(t, c, m.podspec([c]), lab)
    add(m.service(name, port))
for p in m.DEFAULT:
    n = "reference" if p == "monitoring" else p + "-demo"
    d, s = m.app_objects(n, p, "demo-python")
    add(d)
    add(s)
add(
    resource(
        "v1",
        "PersistentVolumeClaim",
        P + "data",
        spec={
            "accessModes": ["ReadWriteOnce"],
            "resources": {"requests": {"storage": "2Gi"}},
        },
    )
)
database(
    "database",
    "db-auth",
    {"persistentVolumeClaim": {"claimName": P + "data"}},
    m.labels(**{"rg-instance": P + "database"}),
)
# DB migration uses an isolated Job, not application credentials or manager ServiceAccount.
script = """set -eu
for i in $(seq 1 100); do
  if psql -Atqc 'SELECT 1' >/dev/null 2>&1; then
    psql -v ON_ERROR_STOP=1 -v auth_pass="$AUTH_PASSWORD" -f /schema/schema.sql
    exit 0
  fi
  sleep 3
done
echo 'Database never became ready' >&2; exit 1
"""
jobc = {
    "name": "schema",
    "image": PG,
    "command": ["/bin/bash", "-c", script],
    "env": [
        env("PGHOST", P + "database"),
        env("PGPORT", "5432"),
        env("PGUSER", "postgres"),
        env("PGDATABASE", "releaseguard"),
        env("PGCONNECT_TIMEOUT", "3"),
        sec("PGPASSWORD", "db-auth", "admin"),
        sec("AUTH_PASSWORD", "postgrest-auth", "password"),
    ],
    "resources": res("30m", "64Mi", "300m", "256Mi"),
    "securityContext": harden(),
    "volumeMounts": [{"name": "schema", "mountPath": "/schema", "readOnly": True}],
}
add(
    resource(
        "batch/v1",
        "Job",
        P + "schema",
        spec={
            "backoffLimit": 2,
            "activeDeadlineSeconds": 600,
            "template": {
                "metadata": {"labels": m.labels(**{"rg-instance": P + "schema"})},
                "spec": {
                    **bare(
                        [jobc],
                        [{"name": "schema", "configMap": {"name": P + "schema"}}],
                    ),
                    "restartPolicy": "Never",
                },
            },
        },
    )
)
c = {
    "name": "postgrest",
    "image": PGRST,
    "ports": [{"containerPort": 3000}],
    "env": [
        sec("PGRST_DB_URI", "postgrest-auth", "uri"),
        sec("PGRST_JWT_SECRET", "jwt-auth", "secret"),
        env("PGRST_DB_SCHEMAS", "api"),
        env("PGRST_DB_POOL", "5"),
        env("PGRST_DB_MAX_ROWS", "500"),
        env("PGRST_SERVER_PORT", "3000"),
        env("PGRST_SERVER_HOST", "0.0.0.0"),
    ],
    "securityContext": harden(),
    "resources": res("50m", "96Mi", "400m", "256Mi"),
    "readinessProbe": {"tcpSocket": {"port": 3000}, "periodSeconds": 5},
}
deploy("postgrest", c)
add(m.service(P + "postgrest", 3000))
# Authentication is a static Manager deployment setting managed by CI/GitOps.
# It is unrelated to application Egress profiles; demo is deliberately open.
auth_mode = os.getenv("RG_AUTH_MODE", "demo")
if auth_mode not in ("demo", "admin"):
    raise ValueError("RG_AUTH_MODE must be demo or admin")
name = P + "manager"
c = m.pycontainer(
    "manager",
    "manager",
    8080,
    [
        sec("RG_TOKEN", "auth", "token"),
        sec("RG_PROBE_TOKEN", "probe-auth", "token"),
        sec("RG_JWT_SECRET", "jwt-auth", "secret"),
        env("RG_AUTH_MODE", auth_mode),
    ],
)
c["readinessProbe"] = {"httpGet": {"path": "/health", "port": 8080}, "periodSeconds": 5}
c["resources"] = res("100m", "128Mi", "500m", "512Mi")
spec = m.podspec([c])
spec.update(serviceAccountName=name, automountServiceAccountToken=True)
deploy("manager", c, spec, recreate=True)
add(m.service(name, 8080))
# Optional split for troubleshooting, single list for first-time installation.
(OUT / "deploy.json").write_text(
    json.dumps(
        {"apiVersion": "v1", "kind": "List", "items": objs},
        indent=2,
        ensure_ascii=False,
    ),
    encoding="utf-8",
)
# Runtime-owned objects must not be reconciled by Argo CD while users edit them.
static = []
seed = []
for o in objs:
    n = o["metadata"]["name"]
    kind = o["kind"]
    mutable_policy = (
        kind == "NetworkPolicy"
        and n.startswith(P + "profile-")
        and n != P + "profile-monitoring"
    )
    mutable_app = n.startswith(P + "app-") and n != P + "app-reference"
    mutable_target = kind == "Deployment" and n in {P + t for t in m.TARGETS}
    (seed if mutable_policy or mutable_app or mutable_target else static).append(o)
for name, items in [("gitops-platform.json", static), ("runtime-seed.json", seed)]:
    (OUT / name).write_text(
        json.dumps(
            {"apiVersion": "v1", "kind": "List", "items": items},
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
# Team platform (Manager, PostgreSQL, PostgREST, RBAC) is already managed by GitOps.
# Export ONLY the testbed resources for an agreed, one-time initialization.
if m.BUILT:
    testbed_names = {P + name for name in ["control", *m.TARGETS]}
    testbed = [
        o
        for o in objs
        if (
            o["kind"] == "NetworkPolicy"
            and (
                o["metadata"]["name"] == P + "default-deny"
                or o["metadata"]["name"].startswith(P + "profile-")
            )
        )
        or (
            o["kind"] in ("Deployment", "Service")
            and (
                o["metadata"]["name"] in testbed_names
                or o["metadata"]["name"].startswith(P + "app-")
            )
        )
    ]
    (OUT / "team-testbed.json").write_text(
        json.dumps(
            {"apiVersion": "v1", "kind": "List", "items": testbed},
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
print(f"{len(objs)} resources, namespace={m.NS}, prefix={P}, built={m.BUILT}")
# Existing V2: apply only code ConfigMap and a dedicated, non-destructive SQL migration Job.
# The migration replaces functions/views, not data/roles/secrets or runtime resource specs.
schema = (ROOT / "schema.sql").read_text(encoding="utf-8")
start = schema.index("CREATE OR REPLACE FUNCTION api.runtime_state()")
end = schema.index("CREATE OR REPLACE FUNCTION api.mark_change")
stat_start = schema.index("CREATE OR REPLACE VIEW api.service_stats")
stat_end = schema.index("CREATE OR REPLACE VIEW api.audit_log")
migration = (
    "\\set ON_ERROR_STOP on\nBEGIN;\n"
    + schema[start:end]
    + schema[stat_start:stat_end]
    + """REVOKE ALL ON FUNCTION api.begin_change(bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION api.begin_change(bigint) TO rg_writer;
COMMIT;
NOTIFY pgrst,'reload schema';
"""
)
(OUT / "migration-v21.sql").write_text(migration, encoding="utf-8")
if not m.BUILT:
    code = next(
        o
        for o in objs
        if o["kind"] == "ConfigMap" and o["metadata"]["name"] == P + "code"
    )
    (OUT / "upgrade-code.json").write_text(
        json.dumps(code, indent=2, ensure_ascii=False), encoding="utf-8"
    )
job = copy.deepcopy(next(o for o in objs if o["kind"] == "Job"))
job["metadata"] = m.meta(P + "schema-v21")
job["spec"]["template"]["metadata"]["labels"]["rg-instance"] = P + "schema-v21"
job["spec"]["template"]["spec"]["volumes"][0]["configMap"]["name"] = P + "schema-v21"
# Use the same proven PostgreSQL client image and existing DB admin credential.
container = job["spec"]["template"]["spec"]["containers"][0]
container["env"] = [e for e in container["env"] if e["name"] != "AUTH_PASSWORD"]
container["command"][2] = container["command"][2].replace(
    ' -v auth_pass="$AUTH_PASSWORD"', ""
)
cm = resource("v1", "ConfigMap", P + "schema-v21", data={"schema.sql": migration})
(OUT / "upgrade-db.json").write_text(
    json.dumps(
        {"apiVersion": "v1", "kind": "List", "items": [cm, job]},
        indent=2,
        ensure_ascii=False,
    ),
    encoding="utf-8",
)
