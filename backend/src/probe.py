import concurrent.futures as cf
import hmac
import http.client
import json
import os
import socket
import socketserver
import time
from http.server import BaseHTTPRequestHandler
from model import PREFIX, TARGETS, now, require_secret


def observe(target, port):
    t = time.monotonic()
    r = {
        "checked_at": now(),
        "target": target,
        "dns_ok": None,
        "tcp_connected": None,
        "http_status": None,
        "identity_ok": None,
        "error": None,
    }
    try:
        # libc DNS has its own timeout, constrained by pod dnsConfig in generated manifests.
        ip = socket.getaddrinfo(
            PREFIX + target, port, socket.AF_INET, socket.SOCK_STREAM
        )[0][4][0]
        r["dns_ok"] = True
        r["resolved_ip"] = ip
    except OSError as e:
        r.update(dns_ok=False, error="DNS: " + str(e))
        return finish(r, t)
    try:
        with socket.create_connection((ip, port), timeout=1.5) as s:
            r["tcp_connected"] = True
            if port == 8080:
                s.settimeout(1.5)
                s.sendall(
                    f"GET / HTTP/1.1\r\nHost: {PREFIX + target}\r\nConnection: close\r\n\r\n".encode()
                )
                response = http.client.HTTPResponse(s)
                response.begin()
                r["http_status"] = response.status
                r["identity_ok"] = (
                    json.loads(response.read(8192)).get("service") == target
                )
    except (OSError, ValueError, AttributeError, http.client.HTTPException) as e:
        if r["tcp_connected"] is None:
            r["tcp_connected"] = False
        r["error"] = str(e)
    return finish(r, t)


def finish(r, t):
    r["response_ms"] = round((time.monotonic() - t) * 1000)
    return r


def check_all():
    items = {"control": 8080, **TARGETS}
    with cf.ThreadPoolExecutor(max_workers=7) as pool:
        return dict(zip(items, pool.map(lambda kv: observe(*kv), items.items())))


def healthy(r):
    return r.get("tcp_connected") is True and (
        r.get("target") == "customer-db"
        or (r.get("http_status") == 200 and r.get("identity_ok") is True)
    )


def judge(expected, r, control, reference):
    if r.get("tcp_connected") is True:
        return ("PASS" if expected else "FAIL", "TCP_CONNECTED")
    if (
        r.get("tcp_connected") is False
        and r.get("dns_ok") is True
        and healthy(control)
        and reference.get("tcp_connected") is True
    ):
        return ("FAIL" if expected else "PASS", "TCP_FAILED_WITH_REFERENCE")
    return "UNKNOWN", "INSUFFICIENT_EVIDENCE"


class Base(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, data, status=200, typ="application/json"):
        b = (
            json.dumps(data, ensure_ascii=False).encode()
            if typ == "application/json"
            else data.encode()
        )
        self.send_response(status)
        self.send_header("Content-Type", typ + "; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)


class Target(Base):
    def do_GET(self):
        status = int(os.getenv("TARGET_HTTP_STATUS", "200"))
        self.send(
            {
                "service": os.environ.get("TARGET", "demo"),
                "status": "healthy" if status == 200 else "error",
            },
            status,
        )


class Probe(Base):
    def do_GET(self):
        if self.path == "/health":
            self.send({"ok": True})
        elif self.path == "/check":
            if not hmac.compare_digest(
                self.headers.get("X-RG-Probe", ""), require_secret("RG_PROBE_TOKEN")
            ):
                return self.send({"error": "unauthorized"}, 401)
            self.send(check_all())
        else:
            self.send({}, 404)


class TCP(socketserver.BaseRequestHandler):
    def handle(self):
        pass
