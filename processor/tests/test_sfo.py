import struct
import tempfile
import unittest
from pathlib import Path

from main import parse_param_sfo


def make_sfo(entries):
    keys = bytearray()
    values = bytearray()
    records = []
    for key, fmt, value in entries:
        key_offset = len(keys)
        keys.extend(key.encode("utf-8") + b"\0")
        if fmt == 0x0204:
            raw = value.encode("utf-8") + b"\0"
        else:
            raw = struct.pack("<I", value)
        value_offset = len(values)
        values.extend(raw)
        records.append((key_offset, fmt, len(raw), len(raw), value_offset))
    key_table_offset = 20 + 16 * len(records)
    data_table_offset = key_table_offset + len(keys)
    header = struct.pack("<4sIIII", b"\0PSF", 0x00000101, key_table_offset, data_table_offset, len(records))
    table = b"".join(struct.pack("<HHIII", *record) for record in records)
    return header + table + keys + values


class ParamSfoTests(unittest.TestCase):
    def test_reads_common_string_and_integer_fields(self):
        payload = make_sfo([
            ("TITLE", 0x0204, "Sample PS3 Game"),
            ("TITLE_ID", 0x0204, "BCUS98111"),
            ("APP_VER", 0x0204, "01.03"),
            ("ATTRIBUTE", 0x0404, 0x00000000),
        ])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "PARAM.SFO"
            path.write_bytes(payload)
            result = parse_param_sfo(path)
        self.assertEqual(result["TITLE"], "Sample PS3 Game")
        self.assertEqual(result["TITLE_ID"], "BCUS98111")
        self.assertEqual(result["APP_VER"], "01.03")
        self.assertEqual(result["ATTRIBUTE"], 0)

    def test_rejects_invalid_magic(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "PARAM.SFO"
            path.write_bytes(b"NOPE" + bytes(32))
            with self.assertRaises(ValueError):
                parse_param_sfo(path)


if __name__ == "__main__":
    unittest.main()
