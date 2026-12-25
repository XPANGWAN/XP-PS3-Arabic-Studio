import io
import unittest

from app.psarc import PsarcError, build_psarc, extract_psarc_file, inspect_psarc, rebuild_psarc


class PsarcTests(unittest.TestCase):
    def test_build_inspect_and_extract_zlib_archive(self):
        files = [
            ("USRDIR/text/menu.txt", "مرحبا".encode("utf-8")),
            ("USRDIR/fonts/main.fnt", bytes(range(256)) * 5),
            ("USRDIR/empty.dat", b""),
        ]
        archive = build_psarc(files)
        info, summary = inspect_psarc(io.BytesIO(archive))
        self.assertEqual(summary["file_count"], 3)
        self.assertEqual(info.block_size, 65536)
        for path, expected in files:
            actual, filename = extract_psarc_file(io.BytesIO(archive), path)
            self.assertEqual(actual, expected)
            self.assertEqual(filename, path.rsplit("/", 1)[-1])

    def test_rebuild_preserves_untouched_entries_and_replaces_selected_file(self):
        original = build_psarc([
            ("USRDIR/text/menu.txt", b"Original"),
            ("USRDIR/fonts/main.fnt", b"font-data"),
        ])
        rebuilt = rebuild_psarc(
            io.BytesIO(original),
            [("USRDIR/text/menu.txt", "ترجمة عربية".encode("utf-8"))],
        )
        changed, _ = extract_psarc_file(io.BytesIO(rebuilt), "USRDIR/text/menu.txt")
        untouched, _ = extract_psarc_file(io.BytesIO(rebuilt), "USRDIR/fonts/main.fnt")
        self.assertEqual(changed, "ترجمة عربية".encode("utf-8"))
        self.assertEqual(untouched, b"font-data")

    def test_rejects_invalid_magic(self):
        with self.assertRaises(PsarcError):
            inspect_psarc(io.BytesIO(b"NOPE" + bytes(64)))

    def test_rejects_traversal_and_duplicate_paths(self):
        with self.assertRaises(PsarcError):
            build_psarc([("../outside.txt", b"x")])
        with self.assertRaises(PsarcError):
            build_psarc([("USRDIR/a.txt", b"x"), ("USRDIR/a.txt", b"y")])

    def test_rejects_unknown_replacement_path(self):
        archive = build_psarc([("USRDIR/a.txt", b"x")])
        with self.assertRaises(PsarcError):
            rebuild_psarc(io.BytesIO(archive), [("USRDIR/missing.txt", b"y")])




    def test_inspect_rejects_oversized_stored_block_table_entry(self):
        archive = bytearray(build_psarc([
            ("USRDIR/a.bin", bytes(range(256)) * 4),
        ], block_size=1024))
        # Two TOC records (manifest + file), followed by 16-bit block sizes.
        block_table_start = 32 + 2 * 30
        file_first_block = int.from_bytes(archive[32 + 30 + 16:32 + 30 + 20], "big")
        self.assertEqual(file_first_block, 1)
        archive[block_table_start + file_first_block * 2:block_table_start + file_first_block * 2 + 2] = (3000).to_bytes(2, "big")
        archive.extend(bytes(3000))
        with self.assertRaises(PsarcError):
            inspect_psarc(io.BytesIO(archive))


    def test_rejects_zlib_stream_that_expands_beyond_declared_block(self):
        import zlib
        archive = bytearray(build_psarc([("USRDIR/a.bin", b"A" * 1024)], block_size=1024))
        info, _ = inspect_psarc(io.BytesIO(archive))
        entry = info.entries[0]
        compressed = zlib.compress(b"A" * 1025)
        archive[entry.offset:entry.offset + len(compressed)] = compressed
        size_offset = 32 + 2 * 30 + entry.first_block * 2
        archive[size_offset:size_offset + 2] = len(compressed).to_bytes(2, "big")
        with self.assertRaises(PsarcError):
            extract_psarc_file(io.BytesIO(archive), "USRDIR/a.bin")

    def test_rejects_trailing_bytes_in_compressed_block(self):
        import zlib
        archive = bytearray(build_psarc([("USRDIR/a.bin", b"A" * 2048)], block_size=2048))
        info, _ = inspect_psarc(io.BytesIO(archive))
        entry = info.entries[0]
        compressed = zlib.compress(b"A" * 2048) + b"junk"
        archive[entry.offset:entry.offset + len(compressed)] = compressed
        size_offset = 32 + 2 * 30 + entry.first_block * 2
        archive[size_offset:size_offset + 2] = len(compressed).to_bytes(2, "big")
        with self.assertRaises(PsarcError):
            extract_psarc_file(io.BytesIO(archive), "USRDIR/a.bin")

if __name__ == "__main__":
    unittest.main()
