import struct
import unittest

from app.pkg_builder import (
    PkgBuildError,
    _crypt_advance,
    _key_context,
    _align16,
    build_debug_game_data_patch_pkg,
)


class PkgBuilderTests(unittest.TestCase):
    def test_builds_debug_game_data_patch_with_valid_layout(self):
        payload = build_debug_game_data_patch_pkg(
            "bles12345",
            [("PS3_GAME/USRDIR/text/menu.txt", b"Arabic translation")],
        )
        magic, revision, platform, meta_offset, meta_count, meta_size, item_count, total_size, data_offset, data_size = struct.unpack_from(
            ">IHHIIIIQQQ", payload, 0
        )
        self.assertEqual(magic, 0x7F504B47)
        self.assertEqual(revision, 0)
        self.assertEqual(platform, 1)
        self.assertEqual(meta_offset, 0xC0)
        self.assertEqual(meta_count, 5)
        self.assertEqual(meta_size, 0x80)
        self.assertEqual(item_count, 3)
        self.assertEqual(total_size, len(payload))
        self.assertEqual(data_offset, 0x140)
        self.assertEqual(total_size, data_size + 0x1A0)
        self.assertTrue(payload[0x30:0x60].startswith(b"CUSTOM-BLES12345_00-"))

        paths = ["USRDIR", "USRDIR/text", "USRDIR/text/menu.txt"]
        table_length = item_count * 0x20 + sum(_align16(len(path.encode("utf-8"))) for path in paths)
        qa_digest = payload[0x60:0x70]
        context = _key_context(qa_digest)
        encrypted_table = payload[data_offset:data_offset + table_length]
        table = _crypt_advance(context, encrypted_table)
        decoded = []
        for index in range(item_count):
            name_offset, name_length, file_offset, file_size, flags, padding = struct.unpack_from(
                ">IIQQII", table, index * 0x20
            )
            name = table[name_offset:name_offset + name_length].decode("utf-8")
            decoded.append((name, file_offset, file_size, flags))
        self.assertEqual([item[0] for item in decoded], paths)
        self.assertEqual(decoded[0][3] & 0x4, 0x4)
        file_entry = decoded[-1]
        encrypted_data = payload[data_offset + file_entry[1]:data_offset + file_entry[1] + _align16(file_entry[2])]
        plain_data = _crypt_advance(context, encrypted_data[:file_entry[2]])
        self.assertEqual(plain_data, b"Arabic translation")

    def test_rejects_paths_outside_usrdir(self):
        with self.assertRaises(PkgBuildError):
            build_debug_game_data_patch_pkg("BLES12345", [("PS3_GAME/ICON0.PNG", b"x")])

    def test_rejects_path_traversal(self):
        with self.assertRaises(PkgBuildError):
            build_debug_game_data_patch_pkg("BLES12345", [("USRDIR/../../outside.txt", b"x")])

    def test_rejects_executable_and_license_files(self):
        for path in ("USRDIR/EBOOT.BIN", "USRDIR/boot.SELF", "USRDIR/license.RAP"):
            with self.subTest(path=path), self.assertRaises(PkgBuildError):
                build_debug_game_data_patch_pkg("BLES12345", [(path, b"x")])

    def test_rejects_invalid_title_id_and_empty_files(self):
        with self.assertRaises(PkgBuildError):
            build_debug_game_data_patch_pkg("BAD", [("USRDIR/text.txt", b"x")])
        with self.assertRaises(PkgBuildError):
            build_debug_game_data_patch_pkg("BLES12345", [("USRDIR/text.txt", b"")])


if __name__ == "__main__":
    unittest.main()
