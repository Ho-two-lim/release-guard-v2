"""PostgreSQL via private PostgREST RPC. No third-party Python dependencies."""

import base64
import hashlib
import hmac
import json
import os
import time
import urllib.request
import urllib.error
from model import PREFIX

VIEWS = {
    "path_status",
    "check_results",
    "expected_policies",
    "incidents",
    "service_status",
    "probe_status",
    "verdict_summary",
    "verdict_by_origin",
    "service_stats",
    "audit_log",
}


def b64(v):
    return base64.urlsafe_b64encode(v).rstrip(b"=").decode()


def jwt(role):
    secret = os.environ["RG_JWT_SECRET"].encode()
    head = b64(b'{"alg":"HS256","typ":"JWT"}')
    body = b64(
        json.dumps(
            {"role": role, "exp": int(time.time()) + 60}, separators=(",", ":")
        ).encode()
    )
    data = f"{head}.{body}"
    return data + "." + b64(hmac.new(secret, data.encode(), hashlib.sha256).digest())


def call(endpoint, body=None, role="rg_writer"):
    url = (
        os.getenv("RG_POSTGREST_URL", "http://" + PREFIX + "postgrest:3000") + endpoint
    )
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode() if body is not None else None,
        method="POST" if body is not None else "GET",
        headers={
            "Authorization": "Bearer " + jwt(role),
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            req, timeout=12
        ) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(
            f"Database API {exc.code}: {exc.read(800).decode(errors='replace')}"
        ) from exc


def runtime():
    return call("/rpc/runtime_state")


def begin_change(revision):
    return call("/rpc/begin_change", {"p_revision": revision})


def change(action, detail, profile=None, allowed=None, app=None, close_reason=None):
    return call(
        "/rpc/mark_change",
        {
            "p_action": action,
            "p_detail": detail,
            "p_profile": profile,
            "p_allowed": allowed,
            "p_app": app,
            "p_close_reason": close_reason,
        },
    )


def commit(payload, revision):
    return call("/rpc/commit_round", {"p_payload": payload, "p_revision": revision})


def read(view, query=""):
    if view not in VIEWS:
        raise ValueError("invalid view")
    return call("/" + view + ("?" + query if query else ""), role="rg_reader")
