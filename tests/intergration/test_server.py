import json
import os
import sys
import threading
import time
import unittest
import urllib.request
import urllib.error
import http.server

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../"))

from app.main import AppHandler

TEST_PORT = 18080
BASE_URL = f"http://localhost:{TEST_PORT}"


def get(path: str):
    """Make a real HTTP GET request to the test server."""
    with urllib.request.urlopen(f"{BASE_URL}{path}") as resp:
        return resp.status, resp.headers.get("Content-Type", ""), resp.read()


def get_json(path: str):
    status, ct, body = get(path)
    return status, json.loads(body)


class IntegrationTestServer(unittest.TestCase):
    """
    Spins up the actual HTTP server in a background thread.
    All tests hit real endpoints over a real socket — no mocking.
    """

    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("localhost", TEST_PORT), AppHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        # Give the server a moment to be ready
        time.sleep(0.3)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    # ── /health ───────────────────────────────────────────────────────────────

    def test_health_status_code(self):
        status, body = get_json("/health")
        self.assertEqual(status, 200)

    def test_health_returns_ok(self):
        _, body = get_json("/health")
        self.assertEqual(body["status"], "ok")

    def test_health_has_uptime(self):
        _, body = get_json("/health")
        self.assertGreaterEqual(body["uptime_seconds"], 0)

    def test_health_content_type(self):
        _, ct, _ = get("/health")
        self.assertIn("application/json", ct)

    # ── /version ──────────────────────────────────────────────────────────────

    def test_version_status_code(self):
        status, _ = get_json("/version")
        self.assertEqual(status, 200)

    def test_version_has_git_sha(self):
        _, body = get_json("/version")
        self.assertIn("git_sha", body)

    def test_version_has_version_field(self):
        _, body = get_json("/version")
        self.assertIn("version", body)

    def test_version_has_env(self):
        _, body = get_json("/version")
        self.assertIn("env", body)

    # ── /metrics ──────────────────────────────────────────────────────────────

    def test_metrics_status_code(self):
        status, _, _ = get("/metrics")
        self.assertEqual(status, 200)

    def test_metrics_content_type_is_text(self):
        _, ct, _ = get("/metrics")
        self.assertIn("text/plain", ct)

    def test_metrics_contains_request_counter(self):
        _, _, body = get("/metrics")
        self.assertIn(b"app_requests_total", body)

    def test_metrics_contains_uptime(self):
        _, _, body = get("/metrics")
        self.assertIn(b"app_uptime_seconds", body)

    def test_metrics_prometheus_format(self):
        _, _, body = get("/metrics")
        text = body.decode()
        self.assertIn("# HELP", text)
        self.assertIn("# TYPE", text)

    # ── 404 ───────────────────────────────────────────────────────────────────

    def test_unknown_route_returns_404(self):
        try:
            get("/this-does-not-exist")
            self.fail("Expected 404 HTTPError")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 404)

    def test_unknown_route_body_has_error_key(self):
        try:
            get("/this-does-not-exist")
        except urllib.error.HTTPError as e:
            body = json.loads(e.read())
            self.assertIn("error", body)

    # ── Counters increment across requests ────────────────────────────────────

    def test_metrics_counter_increases_after_requests(self):
        _, _, before_body = get("/metrics")
        before_text = before_body.decode()

        get("/health")
        get("/version")

        _, _, after_body = get("/metrics")
        after_text = after_body.decode()

        def extract_total(text):
            for line in text.splitlines():
                if line.startswith('app_requests_total{endpoint="total"}'):
                    return int(float(line.split()[-1]))
            return 0

        self.assertGreater(extract_total(after_text), extract_total(before_text))


if __name__ == "__main__":
    unittest.main()
