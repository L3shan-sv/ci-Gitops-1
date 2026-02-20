
Copy

import json
import sys
import os
import unittest
from unittest.mock import patch, MagicMock
from io import BytesIO

# Make app importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../"))

from app.main import (
    handle_health,
    handle_version,
    handle_metrics,
    handle_not_found,
    increment,
    uptime_seconds,
    _request_counts,
    GIT_SHA,
    APP_ENV,
)


def make_handler(path="/"):
    """Build a minimal mock of BaseHTTPRequestHandler for testing route handlers."""
    handler = MagicMock()
    handler.path = path
    handler.command = "GET"
    handler.wfile = BytesIO()

    sent = {}

    def send_response(status):
        sent["status"] = status

    def send_header(k, v):
        sent.setdefault("headers", {})[k] = v

    def end_headers():
        pass

    handler.send_response.side_effect = send_response
    handler.send_header.side_effect = send_header
    handler.end_headers.side_effect = end_headers
    handler._sent = sent
    return handler


class TestHealthEndpoint(unittest.TestCase):
    def test_returns_200(self):
        h = make_handler("/health")
        handle_health(h)
        self.assertEqual(h._sent["status"], 200)

    def test_body_contains_status_ok(self):
        h = make_handler("/health")
        handle_health(h)
        body = json.loads(h.wfile.getvalue())
        self.assertEqual(body["status"], "ok")

    def test_body_contains_uptime(self):
        h = make_handler("/health")
        handle_health(h)
        body = json.loads(h.wfile.getvalue())
        self.assertIn("uptime_seconds", body)
        self.assertIsInstance(body["uptime_seconds"], float)

    def test_body_contains_env(self):
        h = make_handler("/health")
        handle_health(h)
        body = json.loads(h.wfile.getvalue())
        self.assertIn("env", body)


class TestVersionEndpoint(unittest.TestCase):
    def test_returns_200(self):
        h = make_handler("/version")
        handle_version(h)
        self.assertEqual(h._sent["status"], 200)

    def test_body_contains_git_sha(self):
        h = make_handler("/version")
        handle_version(h)
        body = json.loads(h.wfile.getvalue())
        self.assertIn("git_sha", body)

    def test_body_contains_version(self):
        h = make_handler("/version")
        handle_version(h)
        body = json.loads(h.wfile.getvalue())
        self.assertIn("version", body)

    def test_body_contains_env(self):
        h = make_handler("/version")
        handle_version(h)
        body = json.loads(h.wfile.getvalue())
        self.assertIn("env", body)


class TestMetricsEndpoint(unittest.TestCase):
    def test_returns_200(self):
        h = make_handler("/metrics")
        handle_metrics(h)
        self.assertEqual(h._sent["status"], 200)

    def test_content_type_is_text(self):
        h = make_handler("/metrics")
        handle_metrics(h)
        self.assertIn("text/plain", h._sent["headers"]["Content-Type"])

    def test_body_contains_prometheus_lines(self):
        h = make_handler("/metrics")
        handle_metrics(h)
        body = h.wfile.getvalue().decode()
        self.assertIn("app_requests_total", body)
        self.assertIn("app_uptime_seconds", body)

    def test_body_contains_help_and_type(self):
        h = make_handler("/metrics")
        handle_metrics(h)
        body = h.wfile.getvalue().decode()
        self.assertIn("# HELP", body)
        self.assertIn("# TYPE", body)


class TestNotFoundHandler(unittest.TestCase):
    def test_returns_404(self):
        h = make_handler("/does-not-exist")
        handle_not_found(h)
        self.assertEqual(h._sent["status"], 404)

    def test_body_contains_error_key(self):
        h = make_handler("/does-not-exist")
        handle_not_found(h)
        body = json.loads(h.wfile.getvalue())
        self.assertIn("error", body)

    def test_body_contains_path(self):
        h = make_handler("/does-not-exist")
        handle_not_found(h)
        body = json.loads(h.wfile.getvalue())
        self.assertEqual(body["path"], "/does-not-exist")


class TestRequestCounter(unittest.TestCase):
    def test_increment_increases_total(self):
        before = _request_counts["total"]
        increment("health")
        self.assertEqual(_request_counts["total"], before + 1)

    def test_increment_tracks_specific_key(self):
        before = _request_counts.get("health", 0)
        increment("health")
        self.assertEqual(_request_counts["health"], before + 1)


class TestUptime(unittest.TestCase):
    def test_uptime_is_positive_float(self):
        result = uptime_seconds()
        self.assertIsInstance(result, float)
        self.assertGreaterEqual(result, 0)


if __name__ == "__main__":
    unittest.main()