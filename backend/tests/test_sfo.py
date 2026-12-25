import base64
import struct
import unittest

from app.sfo import SFOFormatError, decode_sfo_base64, parse_sfo


def make_sfo():
    title = b"Test Game\x00"
    title_id = struct.pack("<I", 0x12345678)
    keys = b"TITLE\x00TITLE_ID\x00"
    count = 2
    key_offset = 20 + count * 16
    data_offset = key_offset + len(keys)
    header = struct.pack("<4sIIII", b"\x00PSF", 0x00000101, key_offset, data_offset, count)
    first = struct.pack("<HHIII", 0, 0x0204, len(title), 16, 0)
    second = struct.pack("<HHIII", 6, 0x0402, 4, 4, len(title))
    return header + first + second + keys + title + title_id


class SFOParserTests(unittest.TestCase):
    def test_parses_string_and_integer(self):
        result = parse_sfo(make_sfo())
        self.assertEqual(result["entry_count"], 2)
        self.assertEqual(result["values"]["TITLE"], "Test Game")
        self.assertEqual(result["values"]["TITLE_ID"], 0x12345678)

    def test_rejects_bad_magic(self):
        with self.assertRaisesRegex(SFOFormatError, "magic"):
            parse_sfo(b"BAD!" + bytes(40))

    def test_rejects_truncated_table(self):
        with self.assertRaises(SFOFormatError):
            parse_sfo(make_sfo()[:30])

    def test_rejects_invalid_base64(self):
        with self.assertRaisesRegex(SFOFormatError, "Base64"):
            decode_sfo_base64("not base64!")

    def test_decodes_base64(self):
        raw = make_sfo()
        self.assertEqual(decode_sfo_base64(base64.b64encode(raw).decode()), raw)


if __name__ == "__main__":
    unittest.main()
