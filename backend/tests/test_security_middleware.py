import asyncio
import os
import subprocess
import time
from collections import deque
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from app.main import ApiKeyMiddleware, MaxBodySizeMiddleware, RateLimitMiddleware
from starlette.middleware.cors import CORSMiddleware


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
        env["XP_ALLOWED_ORIGINS"] = "https://xpangwan.github.io"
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


    def test_production_startup_fails_without_allowed_origins(self):
        backend_dir = Path(__file__).resolve().parents[1]
        env = os.environ.copy()
        env["XP_ENVIRONMENT"] = "production"
        env["XP_API_KEY"] = "test-production-key"
        env["XP_ALLOWED_ORIGINS"] = ""
        result = subprocess.run(
            [sys.executable, "-c", "import app.main"],
            cwd=backend_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("XP_ALLOWED_ORIGINS must be configured in production", result.stderr)

    def test_production_startup_rejects_wildcard_origin(self):
        backend_dir = Path(__file__).resolve().parents[1]
        env = os.environ.copy()
        env["XP_ENVIRONMENT"] = "production"
        env["XP_API_KEY"] = "test-production-key"
        env["XP_ALLOWED_ORIGINS"] = "*"
        result = subprocess.run(
            [sys.executable, "-c", "import app.main"],
            cwd=backend_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Wildcard CORS origins are not allowed in production", result.stderr)

    def test_production_startup_accepts_configured_api_key(self):
        backend_dir = Path(__file__).resolve().parents[1]
        env = os.environ.copy()
        env["XP_ENVIRONMENT"] = "production"
        env["XP_API_KEY"] = "test-production-key"
        env["XP_ALLOWED_ORIGINS"] = "https://xpangwan.github.io"
        result = subprocess.run(
            [sys.executable, "-c", "import app.main"],
            cwd=backend_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


class MaxBodySizeMiddlewareTests(unittest.TestCase):
    def run_request(self, chunks, content_length=None):
        events = []
        iterator = iter(chunks)
        app_received = []

        async def receive():
            try:
                body = next(iterator)
            except StopIteration:
                return {"type": "http.request", "body": b"", "more_body": False}
            return {"type": "http.request", "body": body, "more_body": bool(iterator.__length_hint__())}

        async def endpoint(scope, receive, send):
            message = await receive()
            app_received.append(message.get("body", b""))
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        async def send(message):
            if message["type"] == "http.response.start":
                events.append(message["status"])

        headers = []
        if content_length is not None:
            headers.append((b"content-length", str(content_length).encode()))
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/test",
            "headers": headers,
            "client": ("127.0.0.1", 1234),
        }
        asyncio.run(MaxBodySizeMiddleware(endpoint, max_bytes=5)(scope, receive, send))
        return events, app_received

    def test_rejects_chunked_body_over_limit(self):
        events, app_received = self.run_request([b"123", b"456"])
        self.assertEqual(events, [413])
        self.assertEqual(app_received, [])

    def test_replays_body_within_limit_to_endpoint(self):
        events, app_received = self.run_request([b"12", b"345"])
        self.assertEqual(events, [200])
        self.assertEqual(app_received, [b"12345"])

    def test_rejects_oversized_content_length_before_reading(self):
        events, app_received = self.run_request([b"123456"], content_length=6)
        self.assertEqual(events, [413])
        self.assertEqual(app_received, [])


class CorsPolicyTests(unittest.TestCase):
    def preflight(self, origin):
        events = []

        async def endpoint(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            if message["type"] == "http.response.start":
                events.append((message["status"], dict(message.get("headers", []))))

        middleware = CORSMiddleware(
            endpoint,
            allow_origins=["https://xpangwan.github.io"],
            allow_credentials=False,
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", "Authorization"],
        )
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "OPTIONS",
            "scheme": "https",
            "path": "/api/v1/capabilities",
            "raw_path": b"/api/v1/capabilities",
            "query_string": b"",
            "headers": [
                (b"origin", origin.encode()),
                (b"access-control-request-method", b"POST"),
                (b"access-control-request-headers", b"authorization,content-type"),
            ],
            "client": ("127.0.0.1", 1234),
            "server": ("example.test", 443),
        }
        asyncio.run(middleware(scope, receive, send))
        return events

    def test_preflight_allows_configured_site_and_required_headers(self):
        events = self.preflight("https://xpangwan.github.io")
        self.assertEqual(events[0][0], 200)
        self.assertEqual(events[0][1][b"access-control-allow-origin"], b"https://xpangwan.github.io")

    def test_preflight_rejects_unconfigured_origin(self):
        events = self.preflight("https://evil.example")
        self.assertEqual(events[0][0], 400)


if __name__ == "__main__":
    unittest.main()
