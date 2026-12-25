import unittest
from fastapi.testclient import TestClient

from app.main import MAX_REQUEST_BODY, app


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_sfo_endpoint_rejects_invalid_base64(self):
        response = self.client.post("/api/v1/inspect-sfo", json={"content_base64": "bad!"})
        self.assertEqual(response.status_code, 422)

    def test_request_body_limit(self):
        response = self.client.post(
            "/api/v1/inspect-sfo",
            content=b"x" * (MAX_REQUEST_BODY + 1),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(response.status_code, 413)

    def test_capabilities_are_explicit(self):
        response = self.client.get("/api/v1/capabilities")
        self.assertEqual(response.status_code, 200)
        items = {item["id"]: item["status"] for item in response.json()}
        self.assertEqual(items["health"], "ready")
        self.assertEqual(items["ps3-iso-udf"], "experimental-read-only")
        self.assertEqual(items["param-sfo"], "ready-read-only")
        self.assertEqual(items["psarc-rebuild"], "not-implemented")
        self.assertEqual(items["pkg-build"], "not-implemented")


if __name__ == "__main__":
    unittest.main()
