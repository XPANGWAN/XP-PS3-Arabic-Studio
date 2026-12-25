import asyncio
import os
import subprocess
import time
from collections import deque
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from app.main import ApiKeyMiddleware, RateLimitMiddleware


async def endpoint(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


class MiddlewareTestHelpers:
    def run_request(self, middleware, path="/api/v1/capabilities", authorization=None):
        events = []
        headers = []
        if authorization is not None:
            headers.append((b"authorization", authorization.encode("latin1")))
        scope = {
            "type": "http",
            "method": "GET",
            "path": path,
            "headers": headers,
            "client": ("127.0.0.1", 1234),
        }

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            if message["type"] == "http.response.start":
                events.append(("response", message["status"], dict(message.get("headers", []))))

        async def tracked_endpoint(scope, receive, send):
            events.append(("app", 200))
            await endpoint(scope, receive, send)

        middleware.app = tracked_endpoint
        asyncio.run(middleware(scope, receive, send))
        return events


class ApiKeyMiddlewareTests(MiddlewareTestHelpers, unittest.TestCase):
    def request(self, path, authorization=None):
        middleware = ApiKeyMiddleware(endpoint)
        middleware.api_key = "test-secret"
        return self.run_request(middleware, path, authorization)

    def test_rejects_missing_or_invalid_api_key(self):
        self.assertTrue(any(event[:2] == ("response", 401) for event in self.request("/api/v1/capabilities")))
        self.assertTrue(any(event[:2] == ("response", 401) for event in self.request("/api/v1/capabilities", "Bearer wrong")))

    def test_accepts_valid_api_key(self):
        self.assertIn(("app", 200), self.request("/api/v1/capabilities", "Bearer test-secret"))

    def test_health_is_public_for_host_health_checks(self):
        self.assertIn(("app", 200), self.request("/health"))


class RateLimitMiddlewareTests(MiddlewareTestHelpers, unittest.TestCase):
    def setUp(self):
        self.middleware = RateLimitMiddleware(endpoint)

    def test_allows_sixty_requests_then_rejects_the_sixty_first(self):
        with patch("app.main.XP_ENVIRONMENT", "production"):
            for _ in range(60):
                events = self.run_request(self.middleware)
                self.assertIn(("app", 200), events)

            events = self.run_request(self.middleware)
        response = next(event for event in events if event[0] == "response")
        self.assertEqual(response[1], 429)
        self.assertEqual(response[2][b"retry-after"], b"60")

    def test_health_checks_do_not_consume_rate_limit(self):
        with patch("app.main.XP_ENVIRONMENT", "production"):
            for _ in range(65):
                events = self.run_request(self.middleware, path="/health")
                self.assertIn(("app", 200), events)

            events = self.run_request(self.middleware)
        self.assertIn(("app", 200), events)

    def test_expired_requests_are_removed_from_the_window(self):
        self.middleware.hits["127.0.0.1"] = deque([time.monotonic() - 61])
        with patch("app.main.XP_ENVIRONMENT", "production"):
            events = self.run_request(self.middleware)
        self.assertIn(("app", 200), events)
        self.assertEqual(len(self.middleware.hits["127.0.0.1"]), 1)

    def test_non_production_environment_does_not_apply_limit(self):
        with patch("app.main.XP_ENVIRONMENT", "development"):
            for _ in range(65):
                events = self.run_request(self.middleware)
        self.assertIn(("app", 200), events)
        self.assertEqual(self.middleware.hits, {})


class ProductionStartupGuardTests(unittest.TestCase):
    def test_production_startup_fails_without_api_key(self):
        backend_dir = Path(__file__).resolve().parents[1]
        env = os.environ.copy()
        env["XP_ENVIRONMENT"] = "production"
        env["XP_API_KEY"] = ""
        result = subprocess.run(
            [sys.executable, "-c", "import app.main"],
            cwd=backend_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("XP_API_KEY must be configured in production", result.stderr)

    def test_production_startup_accepts_configured_api_key(self):
        backend_dir = Path(__file__).resolve().parents[1]
        env = os.environ.copy()
        env["XP_ENVIRONMENT"] = "production"
        env["XP_API_KEY"] = "test-production-key"
        result = subprocess.run(
            [sys.executable, "-c", "import app.main"],
            cwd=backend_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
