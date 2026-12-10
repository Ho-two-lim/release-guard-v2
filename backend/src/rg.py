"""One image, three runtime roles; targets are intentionally synthetic HTTP services."""

import socketserver
import threading
from http.server import ThreadingHTTPServer
from model import MODE, require_secret
from probe import Probe, Target, TCP


def main():
    if MODE == "tcp":
        with socketserver.ThreadingTCPServer(("0.0.0.0", 5432), TCP) as server:
            server.serve_forever()
    elif MODE == "target":
        ThreadingHTTPServer(("0.0.0.0", 8080), Target).serve_forever()
    elif MODE == "probe":
        require_secret("RG_PROBE_TOKEN")
        ThreadingHTTPServer(("0.0.0.0", 9090), Probe).serve_forever()
    elif MODE == "manager":
        from manager import Manager, auth_mode

        # Demo mode skips only the browser-facing Manager credential. The other
        # secrets remain mandatory in BOTH modes; invalid mode fails at startup.
        if auth_mode() == "admin":
            require_secret("RG_TOKEN")
        for key in ("RG_PROBE_TOKEN", "RG_JWT_SECRET"):
            require_secret(key)
        from worker import worker

        threading.Thread(target=worker, daemon=True).start()
        ThreadingHTTPServer(("0.0.0.0", 8080), Manager).serve_forever()
    else:
        raise ValueError("unknown MODE")


if __name__ == "__main__":
    main()
