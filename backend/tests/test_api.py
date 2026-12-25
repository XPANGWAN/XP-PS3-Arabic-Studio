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

    def test_disc_image_upload_inspection(self):
        sector_size = 2048
        image = bytearray(sector_size * 300)
        pvd = memoryview(image)[16 * sector_size:17 * sector_size]
        pvd[0] = 1
        pvd[1:6] = b"CD001"
        pvd[6] = 1
        pvd[40:49] = b"TEST DISC"
        response = self.client.post(
            "/api/v1/inspect-disc-image",
            files={"file": ("test.iso", bytes(image), "application/octet-stream")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sector_size"], sector_size)
        self.assertTrue(response.json()["iso9660_detected"])

    def test_build_translation_pkg_endpoint_returns_debug_pkg(self):
        response = self.client.post(
            "/api/v1/build-translation-pkg",
            data={"title_id": "BLES12345", "paths": ["PS3_GAME/USRDIR/text/menu.txt"]},
            files={"files": ("menu.txt", b"Arabic", "application/octet-stream")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content[:4], bytes((0x7f, 0x50, 0x4b, 0x47)))
        self.assertIn(b"CUSTOM-BLES12345_00-", response.content[0x30:0x60])

    def test_build_translation_pkg_rejects_unsafe_path(self):
        response = self.client.post(
            "/api/v1/build-translation-pkg",
            data={"title_id": "BLES12345", "paths": ["USRDIR/../../outside.txt"]},
            files={"files": ("outside.txt", b"x", "application/octet-stream")},
        )
        self.assertEqual(response.status_code, 422)

    def test_psarc_inspect_extract_and_rebuild_endpoints(self):
        from app.psarc import build_psarc
        archive = build_psarc([("USRDIR/text/menu.txt", b"original")])
        inspected = self.client.post(
            "/api/v1/inspect-psarc",
            files={"file": ("sample.psarc", archive, "application/octet-stream")},
        )
        self.assertEqual(inspected.status_code, 200)
        self.assertEqual(inspected.json()["file_count"], 1)

        extracted = self.client.post(
            "/api/v1/extract-psarc-file",
            data={"path": "USRDIR/text/menu.txt"},
            files={"file": ("sample.psarc", archive, "application/octet-stream")},
        )
        self.assertEqual(extracted.status_code, 200)
        self.assertEqual(extracted.content, b"original")

        rebuilt = self.client.post(
            "/api/v1/rebuild-psarc",
            data={"paths": ["USRDIR/text/menu.txt"]},
            files=[
                ("archive", ("sample.psarc", archive, "application/octet-stream")),
                ("files", ("menu.txt", "ترجمة".encode("utf-8"), "application/octet-stream")),
            ],
        )
        self.assertEqual(rebuilt.status_code, 200)
        from app.psarc import extract_psarc_file
        import io
        changed, _ = extract_psarc_file(io.BytesIO(rebuilt.content), "USRDIR/text/menu.txt")
        self.assertEqual(changed, "ترجمة".encode("utf-8"))


    def test_psarc_endpoints_return_422_for_malformed_archives(self):
        invalid_archive = b"NOPE" + bytes(64)
        inspected = self.client.post(
            "/api/v1/inspect-psarc",
            files={"file": ("invalid.psarc", invalid_archive, "application/octet-stream")},
        )
        self.assertEqual(inspected.status_code, 422)

        extracted = self.client.post(
            "/api/v1/extract-psarc-file",
            data={"path": "USRDIR/a.txt"},
            files={"file": ("invalid.psarc", invalid_archive, "application/octet-stream")},
        )
        self.assertEqual(extracted.status_code, 422)

        rebuilt = self.client.post(
            "/api/v1/rebuild-psarc",
            data={"paths": ["USRDIR/a.txt"]},
            files=[
                ("archive", ("invalid.psarc", invalid_archive, "application/octet-stream")),
                ("files", ("a.txt", b"translation", "application/octet-stream")),
            ],
        )
        self.assertEqual(rebuilt.status_code, 422)


    def test_extract_endpoint_rejects_image_without_supported_udf(self):
        response = self.client.post(
            "/api/v1/extract-disc-file",
            data={"path": "GAME/HELLO.TXT"},
            files={"file": ("plain.iso", bytes(2048 * 300), "application/octet-stream")},
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("UDF", response.json()["detail"])

    def test_disc_image_upload_rejects_too_small_file(self):
        response = self.client.post(
            "/api/v1/inspect-disc-image",
            files={"file": ("small.iso", bytes(2048 * 4), "application/octet-stream")},
        )
        self.assertEqual(response.status_code, 422)

    def test_capabilities_are_explicit(self):
        response = self.client.get("/api/v1/capabilities")
        self.assertEqual(response.status_code, 200)
        items = {item["id"]: item["status"] for item in response.json()}
        self.assertEqual(items["health"], "ready")
        self.assertEqual(items["ps3-iso-udf"], "experimental-extraction")
        self.assertEqual(items["param-sfo"], "ready-read-only")
        self.assertEqual(items["psarc-rebuild"], "experimental-zlib")
        self.assertEqual(items["pkg-build"], "experimental-debug-patch")


if __name__ == "__main__":
    unittest.main()
