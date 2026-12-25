import asyncio
import unittest

from app.main import ApiKeyMiddleware


class ApiKeyMiddlewareTests(unittest.TestCase):
    def request(self, path, authorization=None):
        events = []

        async def app(scope, receive, send):
            events.append(("app", 200))
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        middleware = ApiKeyMiddleware(app)
        middleware.api_key = "test-secret"
        headers = []
        if authorization is not None:
            headers.append((b"authorization", authorization.encode("latin1")))
        scope = {"type": "http", "method": "GET", "path": path, "headers": headers, "client": ("127.0.0.1", 1234)}

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            if message["type"] == "http.response.start":
                events.append(("response", message["status"]))

        asyncio.run(middleware(scope, receive, send))
        return events

    def test_rejects_missing_or_invalid_api_key(self):
        self.assertIn(("response", 401), self.request("/api/v1/capabilities"))
        self.assertIn(("response", 401), self.request("/api/v1/capabilities", "Bearer wrong"))

    def test_accepts_valid_api_key(self):
        self.assertIn(("app", 200), self.request("/api/v1/capabilities", "Bearer test-secret"))

    def test_health_is_public_for_host_health_checks(self):
        self.assertIn(("app", 200), self.request("/health"))


if __name__ == "__main__":
    unittest.main()
