

import http.server
import json
import os
import time
import threading

# ── Build-time metadata injected via Docker ARG ──────────────────────────────
GIT_SHA = os.getenv("GIT_SHA", "local")
APP_ENV = os.getenv("APP_ENV", "development")
APP_VERSION = os.getenv("APP_VERSION", "0.0.0")

# ── Uptime tracking ───────────────────────────────────────────────────────────
START_TIME = time.time()

# ── Simple in-memory request counter for metrics ─────────────────────────────
_lock = threading.Lock()
_request_counts = {"total": 0, "health": 0, "version": 0, "metrics": 0, "not_found": 0}


def increment(key: str):
    with _lock:
        _request_counts["total"] += 1
        _request_counts[key] = _request_counts.get(key, 0) + 1


def uptime_seconds() -> float:
    return round(time.time() - START_TIME, 2)


# ── Response helpers ──────────────────────────────────────────────────────────
def json_response(handler, status: int, payload: dict):
    body = json.dumps(payload, indent=2).encode()
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def text_response(handler, status: int, payload: str):
    body = payload.encode()
    handler.send_response(status)
    handler.send_header("Content-Type", "text/plain; version=0.0.4")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


# ── Route handlers ────────────────────────────────────────────────────────────
def handle_health(handler):
    increment("health")
    json_response(handler, 200, {
        "status": "ok",
        "uptime_seconds": uptime_seconds(),
        "env": APP_ENV,
    })


def handle_version(handler):
    increment("version")
    json_response(handler, 200, {
        "version": APP_VERSION,
        "git_sha": GIT_SHA,
        "env": APP_ENV,
    })


def handle_metrics(handler):
    """
    Exposes metrics in Prometheus text exposition format.
    Prometheus scrapes this endpoint — no external library required.
    """
    increment("metrics")
    lines = [
        "# HELP app_requests_total Total number of requests by endpoint",
        "# TYPE app_requests_total counter",
    ]
    for endpoint, count in _request_counts.items():
        lines.append(f'app_requests_total{{endpoint="{endpoint}"}} {count}')

    lines += [
        "# HELP app_uptime_seconds Seconds since application start",
        "# TYPE app_uptime_seconds gauge",
        f"app_uptime_seconds {uptime_seconds()}",
    ]
    text_response(handler, 200, "\n".join(lines) + "\n")


def handle_not_found(handler):
    increment("not_found")
    json_response(handler, 404, {"error": "not found", "path": handler.path})


# ── Request dispatcher ────────────────────────────────────────────────────────
ROUTES = {
    "/health":  handle_health,
    "/version": handle_version,
    "/metrics": handle_metrics,
}


class AppHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        route = ROUTES.get(self.path, handle_not_found)
        route(self)

    def log_message(self, format, *args):
        # Structured JSON log to stdout — consumed by Fluent Bit → CloudWatch
        entry = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "method": self.command,
            "path": self.path,
            "status": args[1] if len(args) > 1 else "-",
            "env": APP_ENV,
            "git_sha": GIT_SHA,
        }
        print(json.dumps(entry), flush=True)


# ── Server bootstrap ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    port = int(os.getenv("PORT", 8080))
    server = http.server.ThreadingHTTPServer(("0.0.0.0", port), AppHandler)
    print(json.dumps({
        "event": "server_start",
        "port": port,
        "env": APP_ENV,
        "git_sha": GIT_SHA,
        "version": APP_VERSION,
    }), flush=True)
    server.serve_forever()
