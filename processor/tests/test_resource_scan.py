import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from resource_scan import scan_extracted_zip


class ResourceScanTests(unittest.TestCase):
    def make_zip(self, path: Path, entries: dict[str, bytes]) -> None:
        with zipfile.ZipFile(path, "w") as archive:
            for name, payload in entries.items():
                archive.writestr(name, payload)

    def test_classifies_resources_and_extracts_only_supported_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "resources.zip"
            self.make_zip(source, {
                "data/dialogue.json": json.dumps({"intro": "Welcome", "nested": ["Start"]}).encode(),
                "data/menu.xml": b"<root><item>Options</item></root>",
                "data/readme.txt": b"Line one\nLine two",
                "data/icon.png": b"\x89PNG\r\n\x1a\n",
                "data/font.otf": b"OTTO",
                "data/voice.at3": b"audio",
                "data/other.bin": b"binary",
            })
            report = scan_extracted_zip(source)
            self.assertEqual(report["file_count"], 7)
            self.assertEqual(report["category_counts"]["text"], 3)
            self.assertEqual(report["category_counts"]["image"], 1)
            self.assertEqual(report["category_counts"]["font"], 1)
            self.assertEqual(report["category_counts"]["audio"], 1)
            self.assertEqual(report["category_counts"]["unknown"], 1)
            values = {row["text"] for row in report["text_strings"]}
            self.assertTrue({"Welcome", "Start", "Options", "Line one", "Line two"}.issubset(values))

    def test_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "bad.zip"
            self.make_zip(source, {"../outside.txt": b"bad"})
            with self.assertRaisesRegex(ValueError, "path traversal"):
                scan_extracted_zip(source)

    def test_rejects_case_insensitive_duplicate_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "duplicate.zip"
            self.make_zip(source, {"Data/a.txt": b"one", "data/A.TXT": b"two"})
            with self.assertRaisesRegex(ValueError, "duplicate paths"):
                scan_extracted_zip(source)

    def test_does_not_decode_binary_as_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "binary.zip"
            self.make_zip(source, {"strings.txt": b"\xff\xfe\x00"})
            report = scan_extracted_zip(source)
            self.assertEqual(report["text_strings"], [])
            self.assertEqual(report["text_files_scanned"], 1)
            self.assertEqual(report["resource_rows"][0]["text_status"], "non_utf8_skipped")


if __name__ == "__main__":
    unittest.main()
