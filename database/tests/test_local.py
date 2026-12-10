"""Exercise the database contract with disposable local Docker containers."""

import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone

DB_IMAGE = "quay.io/sclorg/postgresql-16-c9s@sha256:e8f74f91c4c4502c3311036ba9ab1efdf0739a0a707a6d8c63b1f0dbec3b4f1b"
API_IMAGE = "ghcr.io/postgrest/postgrest@sha256:5ce030c153500fe90ba157da4da8ba99ab51d3bc7b95e071bd0b544b67a632f7"
VIEWS = (
    "path_status", "check_results", "expected_policies", "incidents",
    "service_status", "probe_status", "verdict_summary", "verdict_by_origin",
    "service_stats", "audit_log",
)


def docker(*args, input_text=None, env=None, check=True):
    return subprocess.run(
        ["docker", *args], input=input_text, env=env, check=check,
        text=True, encoding="utf-8", capture_output=True,
    )


def require(condition, description):
    if not condition:
        raise AssertionError(description)
    print("PASS:", description, flush=True)


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def token(role, secret):
    head = b64(b'{"alg":"HS256","typ":"JWT"}')
    body = b64(json.dumps({"role": role, "exp": int(time.time()) + 120}).encode())
    signed = f"{head}.{body}"
    return signed + "." + b64(hmac.new(secret.encode(), signed.encode(), hashlib.sha256).digest())


def call(base, endpoint, secret, role=None, payload=None):
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if role:
        headers["Authorization"] = "Bearer " + token(role, secret)
    req = urllib.request.Request(
        base + endpoint, headers=headers,
        data=None if payload is None else json.dumps(payload).encode(),
    )
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as res:
            return res.status, json.loads(res.read())
    except urllib.error.HTTPError as err:
        return err.code, None


def main():
    suffix = uuid.uuid4().hex[:10]
    network, db, api = (f"rg-local-{part}-{suffix}" for part in ("net", "db", "api"))
    password, jwt_secret = secrets.token_hex(24), secrets.token_hex(32)
    db_env = dict(os.environ, POSTGRESQL_USER="localtest", POSTGRESQL_PASSWORD=secrets.token_hex(24), POSTGRESQL_DATABASE="localtest")
    api_env = dict(os.environ, PGRST_DB_URI=f"postgres://rg_authenticator:{password}@{db}:5432/localtest", PGRST_DB_SCHEMAS="api", PGRST_JWT_SECRET=jwt_secret)
    api_env.pop("PGRST_DB_ANON_ROLE", None)
    created = []
    network_created = False
    try:
        docker("network", "create", network)
        network_created = True
        print("Starting disposable PostgreSQL (team image digest)", flush=True)
        docker("run", "-d", "--name", db, "--network", network, "--user", "1001230000:0", "-e", "POSTGRESQL_USER", "-e", "POSTGRESQL_PASSWORD", "-e", "POSTGRESQL_DATABASE", DB_IMAGE, env=db_env)
        created.append(db)
        for _ in range(90):
            if docker("exec", db, "pg_isready", "-h", "127.0.0.1", "-q", check=False).returncode == 0:
                break
            time.sleep(1)
        else:
            raise RuntimeError("PostgreSQL readiness timeout")
        sql = (Path(__file__).resolve().parents[1] / "migrations" / "0001_initial_schema.sql").read_text(encoding="utf-8")
        psql = ("exec", "-i", db, "psql", "-X", "-U", "postgres", "-d", "localtest", "-v", "ON_ERROR_STOP=1", "--single-transaction")
        docker(*psql, input_text=sql)
        require(True, "migration applied in one transaction")
        docker(*psql, input_text=f"ALTER ROLE rg_authenticator PASSWORD '{password}';")
        print("Starting disposable PostgREST (team image digest)", flush=True)
        docker("run", "-d", "--name", api, "--network", network, "-p", "127.0.0.1::3000", "-e", "PGRST_DB_URI", "-e", "PGRST_DB_SCHEMAS", "-e", "PGRST_JWT_SECRET", API_IMAGE, env=api_env)
        created.append(api)
        base = "http://" + docker("port", api, "3000/tcp").stdout.strip().splitlines()[0]
        for _ in range(60):
            try:
                if call(base, "/expected_policies", jwt_secret, "rg_reader")[0] == 200:
                    break
            except (OSError, ValueError):
                pass
            time.sleep(1)
        else:
            raise RuntimeError("PostgREST authenticated readiness timeout")
        for view in VIEWS:
            require(call(base, "/" + view, jwt_secret, "rg_reader")[0] == 200, f"reader SELECT {view}")
        require(call(base, "/expected_policies", jwt_secret)[0] in (401, 403), "anonymous access denied")
        require(call(base, "/rpc/begin_change", jwt_secret, "rg_reader", {"p_revision": 0})[0] in (401, 403), "reader mutation denied")
        require(call(base, "/expected_policies", jwt_secret, "rg_writer")[0] in (401, 403), "writer direct view access denied")
        status, state = call(base, "/rpc/runtime_state", jwt_secret, "rg_writer")
        require(status == 200 and state["revision"] == 0 and len(state["policies"]) == 6, "initial runtime state")
        payload = {"round_id": str(uuid.uuid4()), "checked_at": datetime.now(timezone.utc).isoformat(), "rows": [], "evidence": [], "services": {}, "apps": []}
        require(call(base, "/rpc/commit_round", jwt_secret, "rg_writer", {"p_payload": payload, "p_revision": 0}) == (200, True), "writer round commit")
        require(call(base, "/rpc/begin_change", jwt_secret, "rg_writer", {"p_revision": 0}) == (200, 1), "writer revision advance")
        require(call(base, "/rpc/commit_round", jwt_secret, "rg_writer", {"p_payload": payload, "p_revision": 0}) == (200, False), "stale revision rejected")
        print("PASS: local PostgreSQL/PostgREST contract. Team GitOps and ROSA not verified.", flush=True)
    except subprocess.CalledProcessError as exc:
        # Do not print command arguments or credentials. SQL errors may be inspected separately.
        raise RuntimeError(f"Docker command failed (exit {exc.returncode}): {exc.stderr[:3000]}") from None
    finally:
        for name in reversed(created):
            docker("rm", "-fv", name, check=False)
        if network_created:
            docker("network", "rm", network, check=False)


if __name__ == "__main__":
    main()
