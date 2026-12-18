import struct
import main
import tempfile
import unittest
from pathlib import Path

from main import apply_json_translations, build_report, decode_json_resource, decode_xml_resource, discover_assets, inspect_disc_descriptors, inspect_ird_metadata, parse_param_sfo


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


class DiscDescriptorProbeTests(unittest.TestCase):
    @staticmethod
    def make_prefix():
        payload = bytearray(257 * 2048)
        # ISO 9660 primary volume descriptor at sector 16.
        pvd = 16 * 2048
        payload[pvd:pvd + 7] = bytes([1]) + b"CD001" + bytes([1])
        # UDF volume recognition sequence markers.
        payload[17 * 2048 + 1:17 * 2048 + 6] = b"BEA01"
        payload[18 * 2048 + 1:18 * 2048 + 6] = b"NSR03"
        payload[19 * 2048 + 1:19 * 2048 + 6] = b"TEA01"
        # Valid UDF anchor descriptor tag header at sector 256.
        anchor = 256 * 2048
        payload[anchor:anchor + 2] = (2).to_bytes(2, "little")
        payload[anchor + 4] = sum(payload[anchor + i] for i in range(16) if i != 4) & 0xFF
        return bytes(payload)

    def test_detects_iso9660_and_udf_signatures_without_claiming_full_support(self):
        report = inspect_disc_descriptors(self.make_prefix())
        self.assertTrue(report["iso9660"]["present"])
        self.assertEqual(report["iso9660"]["descriptors"][0]["type"], 1)
        self.assertTrue(report["udf"]["recognition_sequence_present"])
        self.assertTrue(report["udf"]["anchor_sector_256_present"])
        self.assertTrue(report["udf"]["anchor_tag_valid"])
        self.assertTrue(any("Signature probe only" in item for item in report["limitations"]))

    def test_reports_missing_udf_and_rejects_too_short_prefix(self):
        payload = bytearray(257 * 2048)
        pvd = 16 * 2048
        payload[pvd:pvd + 7] = bytes([1]) + b"CD001" + bytes([1])
        report = inspect_disc_descriptors(bytes(payload))
        self.assertTrue(report["iso9660"]["present"])
        self.assertFalse(report["udf"]["recognition_sequence_present"])
        with self.assertRaisesRegex(ValueError, "too small"):
            inspect_disc_descriptors(b"short")


class IrdMetadataInspectionTests(unittest.TestCase):
    @staticmethod
    def make_ird(version=6, title_id="BCES12345", title="Sample Game", corrupt_crc=False):
        import zlib
        encoded = title.encode("utf-8")
        payload = bytearray(b"3IRD" + bytes([version]) + title_id.encode("ascii"))
        payload.extend(bytes([len(encoded)]))
        payload.extend(encoded)
        payload.extend(b"4.21" + b"01.00" + b"01.00")
        if version == 7:
            payload.extend((123).to_bytes(4, "little"))
        payload.extend((0).to_bytes(4, "little"))
        payload.extend((0).to_bytes(4, "little"))
        payload.extend(bytes([1]))
        payload.extend(bytes(range(16)))
        payload.extend((2).to_bytes(4, "little"))
        payload.extend((10).to_bytes(8, "little") + bytes([1]) * 16)
        payload.extend((20).to_bytes(8, "little") + bytes([2]) * 16)
        payload.extend((0).to_bytes(4, "little"))
        if version == 9:
            payload.extend(bytes(115))
        payload.extend(bytes(32))
        if version < 9:
            payload.extend(bytes(115))
        payload.extend((456).to_bytes(4, "little"))
        checksum = zlib.crc32(payload) & 0xFFFFFFFF
        if corrupt_crc:
            checksum ^= 1
        payload.extend(checksum.to_bytes(4, "little"))
        return bytes(payload)

    def test_parses_structure_and_crc_for_versions_6_to_9(self):
        for version in (6, 7, 8, 9):
            with self.subTest(version=version):
                result = inspect_ird_metadata(self.make_ird(version=version))
                self.assertEqual(result["version"], version)
                self.assertEqual(result["title_id"], "BCES12345")
                self.assertEqual(result["title"], "Sample Game")
                self.assertEqual(result["region_hash_count"], 1)
                self.assertEqual(result["file_hash_count"], 2)
                self.assertTrue(result["crc32_valid"])
                self.assertEqual(result["version_id"], 123 if version == 7 else None)

    def test_reads_gzip_wrapped_complete_ird(self):
        import gzip
        result = inspect_ird_metadata(gzip.compress(self.make_ird(version=9)))
        self.assertEqual(result["version"], 9)
        self.assertTrue(result["crc32_valid"])

    def test_rejects_invalid_crc_truncation_and_unsupported_versions(self):
        for payload in (
            self.make_ird(corrupt_crc=True),
            self.make_ird()[:-3],
            b"not an IRD",
            self.make_ird(version=5),
        ):
            with self.subTest(payload=payload[:12]):
                with self.assertRaises(ValueError):
                    inspect_ird_metadata(payload)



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

    def test_discovers_assets_for_any_game_without_game_specific_assumptions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game = root / "PS3_GAME"
            (game / "USRDIR").mkdir(parents=True)
            (game / "PARAM.SFO").write_bytes(make_sfo([
                ("TITLE", 0x0204, "Another Game"),
                ("TITLE_ID", 0x0204, "BLES12345"),
            ]))
            (game / "USRDIR" / "strings.xml").write_text("<root/>", encoding="utf-8")
            (game / "USRDIR" / "font.fnt").write_bytes(b"font")
            (game / "USRDIR" / "data.psarc").write_bytes(b"archive")
            (game / "USRDIR" / "logo.dds").write_bytes(b"image")
            previous_limit = main.MAX_FILES_IN_REPORT
            main.MAX_FILES_IN_REPORT = 1
            try:
                report = build_report(root)
            finally:
                main.MAX_FILES_IN_REPORT = previous_limit
        self.assertEqual(report["game_metadata"]["TITLE"], "Another Game")
        self.assertEqual(report["file_count_in_manifest"], 1)
        self.assertEqual(report["asset_discovery"]["scanned_file_count"], report["file_count_total"])
        self.assertEqual(report["game_metadata"]["TITLE_ID"], "BLES12345")
        counts = report["asset_discovery"]["category_counts"]
        self.assertEqual(counts["text_config"], 1)
        self.assertEqual(counts["fonts"], 1)
        self.assertEqual(counts["archives"], 1)
        self.assertEqual(counts["images"], 1)
        self.assertIn("extension_counts", report["asset_discovery"])

    def test_asset_discovery_labels_unknown_files(self):
        report = discover_assets([
            {"path": "PS3_GAME/USRDIR/a.unknown", "size": 1},
            {"path": "PS3_GAME/USRDIR/b.xml", "size": 2},
        ])
        self.assertEqual(report["category_counts"]["other"], 1)
        self.assertEqual(report["category_counts"]["text_config"], 1)
        self.assertIn("not decoded", report["note"])

    def test_extracts_xml_text_nodes_with_stable_element_paths(self):
        result = decode_xml_resource(
            b'<Root><Text id="greeting">Hello</Text><Menu>Start<Hint>Press X</Hint></Menu></Root>'
        )
        self.assertEqual(result["format"], "xml")
        self.assertEqual(result["root"], "Root")
        self.assertEqual(result["entry_count"], 3)
        self.assertEqual(result["entries"][0], {"path": "/Root/Text", "text": "Hello"})
        self.assertEqual(result["entries"][1], {"path": "/Root/Menu", "text": "Start"})
        self.assertEqual(result["entries"][2], {"path": "/Root/Menu/Hint", "text": "Press X"})

    def test_xml_decoder_rejects_malformed_dtd_and_empty_resources(self):
        for payload in (b"", b"<root>", b'<!DOCTYPE root [<!ENTITY x "boom">]><root>&x;</root>'):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    decode_xml_resource(payload)

    def test_xml_decoder_limits_nesting_depth(self):
        payload = (b"<n>" * 258) + b"deep" + (b"</n>" * 258)
        with self.assertRaisesRegex(ValueError, "nesting is too deep"):
            decode_xml_resource(payload)

    def test_extracts_json_string_leaves_with_rfc6901_pointers(self):
        result = decode_json_resource(
            b'{"menu/title":"Start","items":["Play",{"a~b":"Options"}],"enabled":true,"count":4}'
        )
        self.assertEqual(result["format"], "json")
        self.assertEqual(result["entry_count"], 3)
        self.assertEqual(
            result["entries"],
            [
                {"pointer": "/menu~1title", "text": "Start"},
                {"pointer": "/items/0", "text": "Play"},
                {"pointer": "/items/1/a~0b", "text": "Options"},
            ],
        )

    def test_applies_json_translations_without_changing_other_values(self):
        source = b'{"menu/title":"Start","items":["Play",{"a~b":"Options"}],"enabled":true,"count":4}'
        result = apply_json_translations(
            source,
            {"/menu~1title": "ابدأ", "/items/1/a~0b": "الخيارات"},
        )
        self.assertEqual(result["translated_count"], 2)
        self.assertEqual(result["resource"]["menu/title"], "ابدأ")
        self.assertEqual(result["resource"]["items"], ["Play", {"a~b": "الخيارات"}])
        self.assertIs(result["resource"]["enabled"], True)
        self.assertEqual(result["resource"]["count"], 4)

    def test_json_translation_rejects_unknown_pointers_and_non_string_values(self):
        source = b'{"label":"Start"}'
        for mapping in ({"/missing": "x"}, {"/label": 42}):
            with self.subTest(mapping=mapping):
                with self.assertRaises(ValueError):
                    apply_json_translations(source, mapping)

    def test_json_decoder_rejects_invalid_utf8_duplicate_keys_and_nonstandard_numbers(self):
        for payload in (b"\\xff", b'{"x":"one","x":"two"}', b'{"number":NaN}', b'{"broken":'):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    decode_json_resource(payload)

    def test_rejects_invalid_magic(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "PARAM.SFO"
            path.write_bytes(b"NOPE" + bytes(32))
            with self.assertRaises(ValueError):
                parse_param_sfo(path)


if __name__ == "__main__":
    unittest.main()
