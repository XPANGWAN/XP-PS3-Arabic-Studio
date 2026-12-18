import hashlib
import io
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch
import zipfile

from psarc_extract import extract_psarc_to_zip
from main import _read_psarc_entry


class PsarcExtractionTests(unittest.TestCase):
    @staticmethod
    def entry(digest, block_index, length, offset):
        return digest + block_index.to_bytes(4, "big") + length.to_bytes(5, "big") + offset.to_bytes(5, "big")

    def make_archive(self, path, name="folder/file.txt", payload=b"hello"):
        block_size = 64
        manifest = name.encode("utf-8")
        manifest_block = zlib.compress(manifest)
        payload_block = zlib.compress(payload)
        compressed = len(payload_block) < len(payload)
        stored_payload = payload_block if compressed else payload
        stored_sizes = [len(manifest_block), len(stored_payload) if compressed else 0]
        toc_length = 32 + 2 * 30 + 2 * len(stored_sizes)
        manifest_offset = toc_length
        payload_offset = manifest_offset + len(manifest_block)
        manifest_entry = self.entry(bytes(16), 0, len(manifest), manifest_offset)
        digest = hashlib.md5(name.encode(), usedforsecurity=False).digest()
        payload_entry = self.entry(digest, 1, len(payload), payload_offset)
        block_table = b"".join(size.to_bytes(2, "big") for size in stored_sizes)
        header = (
            b"PSAR" + (0x00010004).to_bytes(4, "big") + b"zlib"
            + toc_length.to_bytes(4, "big") + (30).to_bytes(4, "big")
            + (2).to_bytes(4, "big") + block_size.to_bytes(4, "big")
            + (0).to_bytes(4, "big")
        )
        path.write_bytes(header + manifest_entry + payload_entry + block_table + manifest_block + stored_payload)

    def test_extracts_entries_and_preserves_file_ids_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "sample.psarc"
            target = Path(tmp) / "output.zip"
            self.make_archive(source, payload=b"hello world")
            result = extract_psarc_to_zip(source, target)
            self.assertEqual(result["entry_count"], 1)
            self.assertTrue(result["entry_order_preserved"])
            with zipfile.ZipFile(target) as archive:
                self.assertEqual(archive.read("folder/file.txt"), b"hello world")
                metadata = archive.read("xp-psarc-extraction-manifest.json").decode()
                self.assertIn('"file_id": 0', metadata)

    def test_rejects_file_above_configured_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "sample.psarc"
            target = Path(tmp) / "output.zip"
            self.make_archive(source, payload=b"hello")
            with patch("psarc_extract.MAX_PSARC_EXTRACT_FILE_BYTES", 4):
                with self.assertRaisesRegex(ValueError, "per-file"):
                    extract_psarc_to_zip(source, target)

    def test_reads_mixed_raw_and_zlib_multiblock_payload(self):
        first = b"A" * 64
        second = b"raw-block!"
        compressed = zlib.compress(first)
        stream = io.BytesIO(compressed + second)
        entry = {"length": len(first) + len(second), "block_index": 0, "offset": 0}
        decoded = _read_psarc_entry(
            stream, entry, [len(compressed), 0], 64,
            len(compressed) + len(second), "zlib", 1024,
        )
        self.assertEqual(decoded, first + second)

    def test_reads_empty_entry_without_consuming_a_block(self):
        stream = io.BytesIO(b"unused")
        entry = {"length": 0, "block_index": 1, "offset": 6}
        self.assertEqual(_read_psarc_entry(stream, entry, [0], 64, 6, "zlib", 1024), b"")

    def test_rejects_corrupt_compressed_payload(self):
        stream = io.BytesIO(b"not-a-zlib-stream")
        entry = {"length": 64, "block_index": 0, "offset": 0}
        with self.assertRaisesRegex(ValueError, "zlib block is invalid"):
            _read_psarc_entry(stream, entry, [17], 64, 17, "zlib", 1024)

    def test_rejects_block_table_overrun(self):
        stream = io.BytesIO(b"")
        entry = {"length": 65, "block_index": 0, "offset": 0}
        with self.assertRaisesRegex(ValueError, "outside the block-size table"):
            _read_psarc_entry(stream, entry, [0], 64, 0, "zlib", 1024)


if __name__ == "__main__":
    unittest.main()
