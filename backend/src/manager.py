"""Management API with deployment-selected authentication mode.

DEMO: all normal API functions are available without a UI token (trusted lab).
ADMIN: every data and mutation API requires the existing administrator token.
The mode is a server environment setting, not a client-selectable privilege.
Kubernetes/Probe/PostgREST credentials and resource ownership checks are unchanged.
"""

import hmac
import json
import os
import re
import urllib.parse
import urllib.request
import urllib.error
from model import (
    DEFAULT,
    IMAGES,
    LOCK,
    NS,
    PREFIX,
    ROOT,
    TARGETS,
    app_objects,
    now,
    policy,
    require_secret,
)
from cluster import KubeError, kapi, list_apps, own, path
from probe import Base
import store
import worker

NAME = re.compile(r"[a-z](?:[a-z0-9-]{0,28}[a-z0-9])?")


def app_name(b):
    n = b.get("name")
    if not isinstance(n, str) or not NAME.fullmatch(n) or n == "reference":
        raise ValueError(
            "invalid app name (1–30 lowercase DNS characters; reference reserved)"
        )
    return n


def profile_name(b):
    p = b.get("profile")
    if p not in DEFAULT or p == "monitoring":
        raise ValueError("invalid or reserved profile")
    return p


class Conflict(ValueError):
    pass


class PartialChange(RuntimeError):
    pass


class Mutation:
    def __init__(self, revision):
        self.revision = revision
        self.started = False
        self.possibly_changed = False

    def write(self, kind, name, method, body=None):
        if not self.started:
            # If DB cannot confirm the invalidation, do not issue a Kubernetes write.
            if store.begin_change(self.revision) is None:
                raise Conflict(
                    "설정이 변경되었습니다. 최신 상태를 확인한 뒤 다시 요청하세요."
                )
            self.started = True
            worker.DIRTY = True
        previous = self.possibly_changed
        self.possibly_changed = True
        try:
            return kapi(path(kind, name), method, body)
        except KubeError as e:
            # Explicit first-write rejection is not a partial Kubernetes change.
            if 400 <= e.code < 500 and e.code != 408:
                self.possibly_changed = previous
            raise


def patch_policy(p, allowed, m):
    n = PREFIX + "profile-" + p
    old = own("networkpolicies", n)
    body = {"spec": policy(p, allowed)["spec"]}
    if old["metadata"].get("resourceVersion"):
        body["metadata"] = {"resourceVersion": old["metadata"]["resourceVersion"]}
    m.write("networkpolicies", n, "PATCH", body)


def delete_owned(kind, name, m):
    try:
        obj = own(kind, name)
        uid = obj["metadata"].get("uid")
        body = (
            {"apiVersion": "v1", "kind": "DeleteOptions", "preconditions": {"uid": uid}}
            if uid
            else None
        )
        m.write(kind, name, "DELETE", body)
    except KubeError as e:
        if e.code != 404:
            raise


def rollout_annotations():
    return {"releaseguard.io/rollout-at": now()}


def change(action, b):
    rt = store.runtime()
    expected = rt["policies"]
    m = Mutation(rt["revision"])
    try:
        return _change(action, b, rt, expected, m)
    except Exception as exc:
        if not m.possibly_changed:
            raise
        # Never blindly roll back: an API response can be lost after a successful write.
        # This is read-only diagnosis, not a claim of atomic distributed commit.
        detail = "실제 리소스와 기대 상태를 확인하세요. 다음 검사 결과 및 감사 이력을 대조하세요."
        if action in ("policy", "repair", "fault"):
            p = b.get("profile")
            try:
                current = store.runtime()["policies"][p]
                actual = worker.actual_policies({p: current})[p]
                detail = f"재조회: 기대={current}, 선언={actual['declared_targets']}, 명세 일치={actual['matches_expected_manifest']}. 불일치 시 기대 정책으로 복구하세요."
            except Exception:
                try:
                    actual = worker.actual_policies({p: expected[p]})[p]
                    detail = f"DB 확인 불가. 현재 선언={actual['declared_targets']}. DB 복구 후 기대 정책과 비교하세요."
                except Exception:
                    detail = "DB 또는 Kubernetes 상태 재조회 실패. 연결 복구 후 실제 상태를 확인하세요."
        raise PartialChange("부분 변경 가능: " + str(exc) + " / " + detail) from exc


def _change(action, b, rt, expected, m):
    if action == "deploy":
        n = app_name(b)
        p = profile_name(b)
        image = b.get("image")
        if image not in IMAGES:
            raise ValueError("image is not on the allowlist")
        if len(list_apps()) >= 12:
            raise ValueError("maximum 12 applications including reference")
        d, s = app_objects(n, p, image)
        full = d["metadata"]["name"]
        for kind in ("deployments", "services"):
            try:
                kapi(path(kind, full))
            except KubeError as e:
                if e.code != 404:
                    raise
            else:
                raise Conflict("이미 존재하는 앱 또는 Service 이름입니다: " + n)
        m.write("deployments", "", "POST", d)
        m.write("services", "", "POST", s)
        store.change(action, {"app": n, "profile": p, "image": image})
    elif action == "delete":
        n = app_name(b)
        full = PREFIX + "app-" + n
        own("deployments", full)
        delete_owned("services", full, m)
        delete_owned("deployments", full, m)
        store.change(action, {"app": n}, app=n, close_reason="APP_REMOVED")
    elif action == "profile":
        n = app_name(b)
        p = profile_name(b)
        full = PREFIX + "app-" + n
        d = own("deployments", full)
        old = d["metadata"]["labels"].get("rg-profile")
        if old == p:
            raise ValueError("already using this profile")
        meta = {"labels": {"rg-profile": p}, "annotations": rollout_annotations()}
        if d["metadata"].get("resourceVersion"):
            meta["resourceVersion"] = d["metadata"]["resourceVersion"]
        m.write(
            "deployments",
            full,
            "PATCH",
            {
                "metadata": meta,
                "spec": {"template": {"metadata": {"labels": {"rg-profile": p}}}},
            },
        )
        store.change(
            action,
            {"app": n, "from": old, "to": p},
            app=n,
            close_reason="PROFILE_CHANGED",
        )
    elif action in ("policy", "repair", "fault"):
        p = profile_name(b)
        allowed = expected[p]
        if action == "policy":
            if type(b.get("base_revision")) is not int:
                raise ValueError("base_revision is required; reload policy")
            if b["base_revision"] != rt["revision"]:
                raise Conflict(
                    "정책 초안 이후 설정이 변경되었습니다. 최신 정책 불러오기 후 다시 선택하세요."
                )
            a = b.get("allowed")
            if not isinstance(a, list) or any(
                not isinstance(t, str) or t not in TARGETS for t in a
            ):
                raise ValueError("invalid target list")
            a = [t for t in TARGETS if t in a]
            patch_policy(p, a, m)
            store.change(
                action,
                {"profile": p, "before": allowed, "after": a},
                profile=p,
                allowed=a,
            )
        elif action == "repair":
            patch_policy(p, allowed, m)
            store.change(action, {"profile": p, "allowed": allowed})
        else:
            t = b.get("target")
            how = b.get("how")
            if (
                t not in TARGETS
                or how not in ("open", "block")
                or (how == "open" and t in allowed)
                or (how == "block" and t not in allowed)
            ):
                raise ValueError(
                    "choose a denied path to open or an allowed path to block"
                )
            a = [
                x
                for x in TARGETS
                if x in (set(allowed) | {t} if how == "open" else set(allowed) - {t})
            ]
            patch_policy(p, a, m)
            store.change(action, {"profile": p, "target": t, "how": how, "actual": a})
    elif action == "scenario":
        mode = b.get("mode")
        t = b.get("target")
        if mode in ("target-down", "target-up", "http-500", "http-403", "http-normal"):
            if t not in TARGETS:
                raise ValueError("invalid test target")
            n = PREFIX + t
            d = own("deployments", n)
            if mode in ("target-down", "target-up"):
                m.write(
                    "deployments",
                    n,
                    "PATCH",
                    {"spec": {"replicas": 0 if mode == "target-down" else 1}},
                )
            else:
                if TARGETS[t] != 8080:
                    raise ValueError(
                        "HTTP fault is only supported on HTTP test services"
                    )
                cs = d["spec"]["template"]["spec"]["containers"]
                env = cs[0].get("env", [])
                env = [e for e in env if e["name"] != "TARGET_HTTP_STATUS"] + [
                    {
                        "name": "TARGET_HTTP_STATUS",
                        "value": {
                            "http-500": "500",
                            "http-403": "403",
                            "http-normal": "200",
                        }[mode],
                    }
                ]
                cs[0]["env"] = env
                m.write(
                    "deployments",
                    n,
                    "PATCH",
                    {"spec": {"template": {"spec": {"containers": cs}}}},
                )
            store.change(action, {"mode": mode, "target": t})
        elif mode in ("app-down", "app-up"):
            n = app_name(b)
            full = PREFIX + "app-" + n
            own("deployments", full)
            m.write(
                "deployments",
                full,
                "PATCH",
                {
                    "metadata": {"annotations": rollout_annotations()},
                    "spec": {"replicas": 0 if mode == "app-down" else 1},
                },
            )
            store.change(action, {"mode": mode, "app": n})
        else:
            raise ValueError("invalid scenario")
    else:
        raise ValueError("unknown action")
    return {
        "ok": True,
        "message": "Kubernetes 요청 처리 완료. 다음 검사 라운드에서 실제 상태를 확인하세요.",
    }


def auth_mode():
    # Only the deployment operator (or GitOps) selects this setting. Never accept
    # a mode from a request header/body, query parameter, cookie or UI selection.
    value = os.getenv("RG_AUTH_MODE", "demo")
    if value not in ("demo", "admin"):
        raise RuntimeError("RG_AUTH_MODE must be demo or admin")
    return value


class Manager(Base):
    def auth(self):
        if auth_mode() == "demo":
            return True
        return hmac.compare_digest(
            self.headers.get("X-RG-Token", "").encode("utf-8"),
            require_secret("RG_TOKEN").encode("utf-8"),
        )

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        p = u.path
        if p in ("/health", "/healthz"):
            return self.send({"ok": True})
        if p == "/":
            with open(ROOT + "/index.html", encoding="utf-8") as f:
                return self.send(
                    f.read().replace("__RG_AUTH_MODE__", auth_mode()), typ="text/html"
                )
        # Public mode metadata contains no credential; useful for CI smoke checks.
        if p == "/api/access-mode":
            return self.send(
                {"mode": auth_mode(), "authentication_required": auth_mode() == "admin"}
            )
        if not self.auth():
            return self.send({"error": "unauthorized"}, 401)
        try:
            if p == "/api/state":
                with LOCK:
                    return self.send(worker.state())
            if p == "/api/app-preview":
                n = app_name(
                    {"name": urllib.parse.parse_qs(u.query).get("name", [""])[0]}
                )
                full = PREFIX + "app-" + n
                own("deployments", full)
                own("services", full)
                req = urllib.request.Request(
                    f"http://{full}.{NS}.svc.cluster.local:8080/"
                )

                # Disable redirects to keep preview limited to managed services.
                class NoRedirect(urllib.request.HTTPRedirectHandler):
                    def redirect_request(self, *args, **kwargs):
                        return None

                with urllib.request.build_opener(
                    urllib.request.ProxyHandler({}), NoRedirect()
                ).open(req, timeout=3) as r:
                    return self.send(
                        {
                            "status": r.status,
                            "body": r.read(2048).decode(errors="replace"),
                        }
                    )
            if p.startswith("/api/") and p[5:] in store.VIEWS:
                with LOCK:
                    if (
                        p[5:]
                        in {
                            "path_status",
                            "service_status",
                            "probe_status",
                            "verdict_summary",
                            "verdict_by_origin",
                        }
                        and worker.DIRTY
                    ):
                        return self.send(
                            {"error": "재검사 중: 최신 결과가 아직 없습니다."}, 503
                        )
                    return self.send(store.read(p[5:], u.query))
            return self.send({"error": "not found"}, 404)
        except Exception as e:
            return self.send({"error": str(e)}, 503)

    def do_POST(self):
        if not self.auth():
            # Consume only a bounded body before rejecting the request. Closing a
            # socket with unread request data can reset the response on Windows.
            # Do not parse or execute any unauthenticated request.
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                n = 0
            if 0 < n <= 8192:
                self.connection.settimeout(3)
                try:
                    self.rfile.read(n)
                except OSError:
                    self.close_connection = True
                    return
            return self.send({"error": "unauthorized"}, 401)
        p = urllib.parse.urlsplit(self.path).path
        if p not in {
            "/api/deploy",
            "/api/delete",
            "/api/profile",
            "/api/policy",
            "/api/repair",
            "/api/fault",
            "/api/scenario",
        }:
            return self.send({"error": "not found"}, 404)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 8192:
                raise ValueError("invalid body size")
            b = json.loads(self.rfile.read(n))
            if not isinstance(b, dict):
                raise ValueError("expected JSON object")
            with LOCK:
                result = change(p[5:], b)
            return self.send(result)
        except Conflict as e:
            return self.send({"error": str(e), "partial": False}, 409)
        except ValueError as e:
            return self.send({"error": str(e), "partial": False}, 400)
        except PartialChange as e:
            return self.send({"error": str(e), "partial": True}, 503)
        except KubeError as e:
            return self.send(
                {"error": str(e), "partial": False},
                e.code if 400 <= e.code < 500 else 503,
            )
        except Exception as e:
            return self.send({"error": str(e), "partial": False}, 503)
