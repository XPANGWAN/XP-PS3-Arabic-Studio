import unittest
from fastapi.testclient import TestClient
from app.main import app

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_capabilities_are_explicit(self):
        response = self.client.get("/api/v1/capabilities")
        self.assertEqual(response.status_code, 200)
        items = {item["id"]: item["status"] for item in response.json()}
        self.assertEqual(items["health"], "ready")
        self.assertEqual(items["ps3-iso-udf"], "not-implemented")
        self.assertEqual(items["psarc-rebuild"], "not-implemented")
        self.assertEqual(items["pkg-build"], "not-implemented")

if __name__ == "__main__":
    unittest.main()
