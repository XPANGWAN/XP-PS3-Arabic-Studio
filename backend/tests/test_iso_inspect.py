import io
import struct
import unittest

from app.iso_inspect import SECTOR_SIZE, DiscImageError, inspect_disc_image, _parse_file_identifier_descriptors, _inspect_root_file_entry, _read_root_directory_extents


def set_tag(block, tag_id, location, body_length=0):
    struct.pack_into("<HHBBHHHI", block, 0, tag_id, 2, 0, 0, 1, 0, body_length, location)
    crc = 0
    for byte in block[16:16 + body_length]:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    struct.pack_into("<H", block, 8, crc)
    block[4] = (sum(block[:4]) + sum(block[5:16])) & 0xFF


def make_udf_anchor():
    block = bytearray(SECTOR_SIZE)
    struct.pack_into("<IIII", block, 16, 4 * SECTOR_SIZE, 300, 0, 0)
    set_tag(block, 2, 256, 16)
    return bytes(block)


def make_vds_descriptor(tag_id, sector):
    block = bytearray(SECTOR_SIZE)
    if tag_id == 1:
        block[24:34] = b"XP DISC\x00\x00\x08"
        struct.pack_into("<H", block, 56, 1)
        struct.pack_into("<I", block, 20, 1)
        set_tag(block, tag_id, sector, 64)
    elif tag_id == 5:
        struct.pack_into("<H", block, 22, 0)
        struct.pack_into("<I", block, 188, 400)
        struct.pack_into("<I", block, 192, 10000)
        set_tag(block, tag_id, sector, 196)
    elif tag_id == 6:
        block[84:94] = b"XP LOGICAL"
        block[211] = 8
        struct.pack_into("<I", block, 212, SECTOR_SIZE)
        struct.pack_into("<IIH", block, 248, SECTOR_SIZE, 2, 0)
        struct.pack_into("<II", block, 264, 6, 1)
        block[440:446] = bytes((1, 6, 1, 0, 0, 0))
        set_tag(block, tag_id, sector, 446)
    else:
        set_tag(block, tag_id, sector, 0)
    return bytes(block)



def make_file_set_descriptor():
    block = bytearray(SECTOR_SIZE)
    struct.pack_into("<IIH", block, 400, SECTOR_SIZE, 3, 0)
    block[304:314] = b"XP FILESET"
    block[335] = 8
    set_tag(block, 256, 2, 472)
    return bytes(block)



def make_root_file_entry(directory_length):
    block = bytearray(SECTOR_SIZE)
    block[25] = 4  # Directory
    struct.pack_into("<H", block, 30, 0)  # Short Allocation Descriptors
    struct.pack_into("<Q", block, 56, directory_length)
    struct.pack_into("<Q", block, 64, 1)
    struct.pack_into("<I", block, 168, 0)
    struct.pack_into("<I", block, 172, 8)
    struct.pack_into("<II", block, 176, SECTOR_SIZE, 4)
    set_tag(block, 261, 3, 168)
    return bytes(block)


def make_file_identifier_descriptor(name="GAME", characteristics=0, icb_location=5, tag_location=4):
    identifier = bytes((8,)) + name.encode("latin-1")
    descriptor_length = 38 + len(identifier)
    aligned_length = (descriptor_length + 3) & ~3
    block = bytearray(SECTOR_SIZE)
    struct.pack_into("<H", block, 16, 1)
    block[18] = characteristics
    block[19] = len(identifier)
    struct.pack_into("<IIH", block, 20, SECTOR_SIZE, icb_location, 0)
    struct.pack_into("<H", block, 36, 0)
    block[38:38 + len(identifier)] = identifier
    set_tag(block, 257, tag_location, descriptor_length - 16)
    return bytes(block[:aligned_length])


def make_regular_file_entry():
    block = bytearray(SECTOR_SIZE)
    block[25] = 5  # Regular file
    struct.pack_into("<H", block, 30, 3)  # Embedded allocation descriptors
    struct.pack_into("<Q", block, 56, 4)
    struct.pack_into("<I", block, 168, 0)
    struct.pack_into("<I", block, 172, 4)
    block[176:180] = b"DATA"
    set_tag(block, 261, 6, 164)
    return bytes(block)


def make_child_directory_file_entry():
    block = bytearray(SECTOR_SIZE)
    embedded_fid = make_file_identifier_descriptor("SELF", 2, 5, 5)
    block[25] = 4
    struct.pack_into("<H", block, 30, 3)  # Embedded allocation descriptors
    struct.pack_into("<Q", block, 56, len(embedded_fid))
    struct.pack_into("<I", block, 168, 0)
    struct.pack_into("<I", block, 172, len(embedded_fid))
    block[176:176 + len(embedded_fid)] = embedded_fid
    set_tag(block, 261, 5, 160 + len(embedded_fid))
    return bytes(block)


class DiscImageInspectionTests(unittest.TestCase):
    def test_detects_iso_primary_volume_descriptor(self):
        image = bytearray(SECTOR_SIZE * 300)
        pvd = memoryview(image)[16 * SECTOR_SIZE:17 * SECTOR_SIZE]
        pvd[0] = 1
        pvd[1:6] = b"CD001"
        pvd[6] = 1
        pvd[40:49] = b"TEST DISC"
        struct.pack_into("<I", pvd, 80, 300)
        struct.pack_into("<H", pvd, 128, SECTOR_SIZE)
        result = inspect_disc_image(io.BytesIO(image))
        self.assertTrue(result["iso9660_detected"])
        self.assertEqual(result["iso9660"]["volume_identifier"], "TEST DISC")
        self.assertEqual(result["iso9660"]["logical_block_size"], SECTOR_SIZE)

    def test_detects_udf_recognition_and_anchor(self):
        image = bytearray(SECTOR_SIZE * 600)
        vrs = memoryview(image)[16 * SECTOR_SIZE:19 * SECTOR_SIZE]
        vrs[1:6] = b"BEA01"
        vrs[SECTOR_SIZE + 1:SECTOR_SIZE + 6] = b"NSR03"
        vrs[2 * SECTOR_SIZE + 1:2 * SECTOR_SIZE + 6] = b"TEA01"
        image[256 * SECTOR_SIZE:257 * SECTOR_SIZE] = make_udf_anchor()
        result = inspect_disc_image(io.BytesIO(image))
        self.assertTrue(result["udf"]["detected"])
        self.assertEqual(result["udf"]["revision_marker"], "NSR03")
        self.assertTrue(result["udf"]["anchor_found"])
        self.assertTrue(result["udf"]["anchor_descriptors"][0]["tag"]["descriptor_crc_valid"])

    def test_follows_main_vds_and_reads_partition_geometry(self):
        image = bytearray(SECTOR_SIZE * 600)
        vrs = memoryview(image)[16 * SECTOR_SIZE:19 * SECTOR_SIZE]
        vrs[1:6] = b"BEA01"
        vrs[SECTOR_SIZE + 1:SECTOR_SIZE + 6] = b"NSR03"
        vrs[2 * SECTOR_SIZE + 1:2 * SECTOR_SIZE + 6] = b"TEA01"
        image[256 * SECTOR_SIZE:257 * SECTOR_SIZE] = make_udf_anchor()
        for index, tag_id in enumerate((1, 5, 6, 8)):
            sector = 300 + index
            image[sector * SECTOR_SIZE:(sector + 1) * SECTOR_SIZE] = make_vds_descriptor(tag_id, sector)
        image[402 * SECTOR_SIZE:403 * SECTOR_SIZE] = make_file_set_descriptor()
        directory_data = make_file_identifier_descriptor("GAME", 0, 6) + make_file_identifier_descriptor("SUBDIR", 2, 5)
        image[403 * SECTOR_SIZE:404 * SECTOR_SIZE] = make_root_file_entry(len(directory_data))
        image[404 * SECTOR_SIZE:404 * SECTOR_SIZE + len(directory_data)] = directory_data
        image[405 * SECTOR_SIZE:406 * SECTOR_SIZE] = make_child_directory_file_entry()
        image[406 * SECTOR_SIZE:407 * SECTOR_SIZE] = make_regular_file_entry()
        result = inspect_disc_image(io.BytesIO(image))
        udf = result["udf"]
        self.assertTrue(udf["main_volume_descriptor_sequence"]["complete"])
        self.assertEqual(udf["primary_volume_descriptors"][0]["volume_sequence_number"], 1)
        self.assertEqual(udf["primary_volume_descriptors"][0]["primary_volume_descriptor_number"], 1)
        self.assertEqual(udf["partition_descriptors"][0]["partition_start_sector"], 400)
        self.assertEqual(udf["partition_descriptors"][0]["partition_length_sectors"], 10000)
        self.assertEqual(udf["logical_volume_descriptors"][0]["logical_block_size"], SECTOR_SIZE)
        self.assertEqual(udf["logical_volume_descriptors"][0]["logical_volume_identifier"], "XP LOGICAL")
        self.assertTrue(udf["logical_volume_descriptors"][0]["partition_map_table_valid"])
        self.assertEqual(udf["file_set_descriptor"]["status"], "parsed")
        self.assertEqual(udf["file_set_descriptor"]["file_set_identifier"], "XP FILESET")
        self.assertEqual(udf["file_set_descriptor"]["root_directory_icb"]["location_block"], 3)
        self.assertEqual(udf["root_directory_file_entry"]["status"], "parsed")
        self.assertEqual(udf["root_directory_file_entry"]["kind"], "file-entry")
        self.assertEqual(udf["root_directory_file_entry"]["file_type"], 4)
        self.assertEqual(udf["root_directory_file_entry"]["allocation_descriptor_type"], 0)
        self.assertEqual(udf["root_directory_file_entry"]["allocation_descriptor_count"], 1)
        self.assertEqual(udf["root_directory_file_entry"]["directory_entries"][0]["name"], "GAME")
        self.assertEqual(udf["root_directory_file_entry"]["directory_entries"][0]["file_entry"]["file_type"], 5)
        self.assertEqual(udf["root_directory_file_entry"]["directory_entries"][0]["file_entry"]["information_length"], 4)
        self.assertEqual(udf["root_directory_file_entry"]["directory_entries"][0]["icb"]["location_block"], 6)
        self.assertEqual(udf["root_directory_file_entry"]["directory_entries"][0]["file_entry"]["file_type"], 5)
        self.assertEqual(udf["root_directory_file_entry"]["directory_entries"][0]["file_entry"]["information_length"], 4)
        self.assertEqual(udf["root_directory_file_entry"]["directory_entries"][1]["name"], "SUBDIR")
        nested = udf["root_directory_file_entry"]["directory_entries"][1]["children"][0]
        self.assertEqual(nested["name"], "SELF")
        self.assertEqual(nested["children"], [])
        self.assertTrue(any("loop detected" in warning for warning in nested["child_warnings"]))

    def test_parses_extended_file_entry_with_long_allocation_descriptor(self):
        image = bytearray(SECTOR_SIZE * 600)
        block = bytearray(SECTOR_SIZE)
        block[25] = 4
        struct.pack_into("<H", block, 30, 1)
        struct.pack_into("<Q", block, 56, SECTOR_SIZE)
        struct.pack_into("<Q", block, 72, 1)
        struct.pack_into("<I", block, 208, 0)
        struct.pack_into("<I", block, 212, 16)
        struct.pack_into("<IIH", block, 216, SECTOR_SIZE, 7, 0)
        set_tag(block, 266, 3, 216)
        image[403 * SECTOR_SIZE:404 * SECTOR_SIZE] = block
        logical_volume = {
            "logical_block_size": SECTOR_SIZE,
            "partition_maps": [{"kind": "type-1-physical", "partition_number": 0}],
        }
        partitions = [{"partition_number": 0, "partition_start_sector": 400, "partition_length_sectors": 10000}]
        root_icb = {"extent_type": 0, "length_bytes": SECTOR_SIZE, "location_block": 3, "partition_reference": 0}
        result = _inspect_root_file_entry(io.BytesIO(image), 600, logical_volume, partitions, root_icb)
        self.assertEqual(result["status"], "parsed")
        self.assertEqual(result["kind"], "extended-file-entry")
        self.assertEqual(result["allocation_descriptors"][0]["type"], "long")
        self.assertEqual(result["allocation_descriptors"][0]["location_block"], 7)

    def test_parses_extended_file_entry_with_extended_allocation_descriptor(self):
        image = bytearray(SECTOR_SIZE * 600)
        block = bytearray(SECTOR_SIZE)
        block[25] = 4
        struct.pack_into("<H", block, 30, 2)
        struct.pack_into("<Q", block, 56, SECTOR_SIZE)
        struct.pack_into("<Q", block, 72, 1)
        struct.pack_into("<I", block, 208, 0)
        struct.pack_into("<I", block, 212, 20)
        struct.pack_into("<IIIIH", block, 216, SECTOR_SIZE, SECTOR_SIZE, SECTOR_SIZE, 8, 0)
        set_tag(block, 266, 3, 220)
        image[403 * SECTOR_SIZE:404 * SECTOR_SIZE] = block
        logical_volume = {
            "logical_block_size": SECTOR_SIZE,
            "partition_maps": [{"kind": "type-1-physical", "partition_number": 0}],
        }
        partitions = [{"partition_number": 0, "partition_start_sector": 400, "partition_length_sectors": 10000}]
        root_icb = {"extent_type": 0, "length_bytes": SECTOR_SIZE, "location_block": 3, "partition_reference": 0}
        result = _inspect_root_file_entry(io.BytesIO(image), 600, logical_volume, partitions, root_icb)
        self.assertEqual(result["status"], "parsed")
        self.assertEqual(result["allocation_descriptors"][0]["type"], "extended")
        self.assertEqual(result["allocation_descriptors"][0]["recorded_length_bytes"], SECTOR_SIZE)
        self.assertEqual(result["allocation_descriptors"][0]["location_block"], 8)

    def test_rejects_file_identifier_with_invalid_crc(self):
        descriptor = bytearray(make_file_identifier_descriptor())
        descriptor[38] ^= 1
        entries, warnings = _parse_file_identifier_descriptors([(4, bytes(descriptor))])
        self.assertEqual(entries, [])
        self.assertTrue(any("failed CRC validation" in warning for warning in warnings))

    def test_rejects_anchor_with_invalid_descriptor_crc(self):
        image = bytearray(SECTOR_SIZE * 600)
        anchor = bytearray(make_udf_anchor())
        anchor[16] ^= 1  # Keep the tag checksum intact but invalidate the descriptor CRC.
        image[256 * SECTOR_SIZE:257 * SECTOR_SIZE] = anchor
        result = inspect_disc_image(io.BytesIO(image))
        self.assertFalse(result["udf"]["anchor_found"])

    def test_rejects_vds_extent_outside_image(self):
        image = bytearray(SECTOR_SIZE * 300)
        anchor = bytearray(SECTOR_SIZE)
        struct.pack_into("<IIII", anchor, 16, SECTOR_SIZE * 4, 999, 0, 0)
        set_tag(anchor, 2, 256, 16)
        image[256 * SECTOR_SIZE:257 * SECTOR_SIZE] = anchor
        result = inspect_disc_image(io.BytesIO(image))
        vds = result["udf"]["main_volume_descriptor_sequence"]
        self.assertFalse(vds["complete"])
        self.assertIn("outside", vds["warnings"][0])

    def test_rejects_too_small_image(self):
        with self.assertRaises(DiscImageError):
            inspect_disc_image(io.BytesIO(bytes(SECTOR_SIZE * 4)))


    def test_extracts_embedded_udf_regular_file(self):
        image = bytearray(SECTOR_SIZE * 600)
        vrs = memoryview(image)[16 * SECTOR_SIZE:19 * SECTOR_SIZE]
        vrs[1:6] = b"BEA01"
        vrs[SECTOR_SIZE + 1:SECTOR_SIZE + 6] = b"NSR03"
        vrs[2 * SECTOR_SIZE + 1:2 * SECTOR_SIZE + 6] = b"TEA01"
        image[256 * SECTOR_SIZE:257 * SECTOR_SIZE] = make_udf_anchor()
        for index, tag_id in enumerate((1, 5, 6, 8)):
            sector = 300 + index
            image[sector * SECTOR_SIZE:(sector + 1) * SECTOR_SIZE] = make_vds_descriptor(tag_id, sector)
        image[402 * SECTOR_SIZE:403 * SECTOR_SIZE] = make_file_set_descriptor()
        directory_data = make_file_identifier_descriptor("HELLO.TXT", 0, 6)
        image[403 * SECTOR_SIZE:404 * SECTOR_SIZE] = make_root_file_entry(len(directory_data))
        image[404 * SECTOR_SIZE:404 * SECTOR_SIZE + len(directory_data)] = directory_data
        image[406 * SECTOR_SIZE:407 * SECTOR_SIZE] = make_regular_file_entry()
        from app.iso_inspect import extract_disc_file
        payload, filename = extract_disc_file(io.BytesIO(image), "HELLO.TXT")
        self.assertEqual(payload, b"DATA")
        self.assertEqual(filename, "HELLO.TXT")

    def test_extracts_recorded_udf_regular_file_extent(self):
        image = bytearray(SECTOR_SIZE * 600)
        vrs = memoryview(image)[16 * SECTOR_SIZE:19 * SECTOR_SIZE]
        vrs[1:6] = b"BEA01"
        vrs[SECTOR_SIZE + 1:SECTOR_SIZE + 6] = b"NSR03"
        vrs[2 * SECTOR_SIZE + 1:2 * SECTOR_SIZE + 6] = b"TEA01"
        image[256 * SECTOR_SIZE:257 * SECTOR_SIZE] = make_udf_anchor()
        for index, tag_id in enumerate((1, 5, 6, 8)):
            sector = 300 + index
            image[sector * SECTOR_SIZE:(sector + 1) * SECTOR_SIZE] = make_vds_descriptor(tag_id, sector)
        image[402 * SECTOR_SIZE:403 * SECTOR_SIZE] = make_file_set_descriptor()
        directory_data = make_file_identifier_descriptor("RECORDED.TXT", 0, 6)
        image[403 * SECTOR_SIZE:404 * SECTOR_SIZE] = make_root_file_entry(len(directory_data))
        image[404 * SECTOR_SIZE:404 * SECTOR_SIZE + len(directory_data)] = directory_data
        file_entry = bytearray(SECTOR_SIZE)
        file_entry[25] = 5
        struct.pack_into("<H", file_entry, 30, 0)
        struct.pack_into("<Q", file_entry, 56, 4)
        struct.pack_into("<Q", file_entry, 64, 1)
        struct.pack_into("<I", file_entry, 168, 0)
        struct.pack_into("<I", file_entry, 172, 8)
        struct.pack_into("<II", file_entry, 176, 4, 7)
        set_tag(file_entry, 261, 6, 168)
        image[406 * SECTOR_SIZE:407 * SECTOR_SIZE] = file_entry
        image[407 * SECTOR_SIZE:407 * SECTOR_SIZE + 4] = b"DATA"
        from app.iso_inspect import extract_disc_file
        payload, filename = extract_disc_file(io.BytesIO(image), "RECORDED.TXT")
        self.assertEqual(payload, b"DATA")
        self.assertEqual(filename, "RECORDED.TXT")

    def test_extract_rejects_parent_path_components(self):
        from app.iso_inspect import extract_disc_file
        with self.assertRaises(DiscImageError):
            extract_disc_file(io.BytesIO(bytes(SECTOR_SIZE * 600)), "../outside.txt")


    def test_rejects_truncated_file_identifier_descriptor(self):
        descriptor = make_file_identifier_descriptor("TRUNCATED")
        descriptor_length = 16 + struct.unpack_from("<H", descriptor, 10)[0]
        truncated = descriptor[:descriptor_length - 1]
        entries, warnings = _parse_file_identifier_descriptors([(4, truncated)])
        self.assertEqual(entries, [])
        self.assertTrue(any("truncated" in warning for warning in warnings))


    def test_extended_directory_extent_uses_information_length_not_padding(self):
        image = bytearray(SECTOR_SIZE * 600)
        image[110 * SECTOR_SIZE:110 * SECTOR_SIZE + 8] = b"ABCDPAD!"
        image[111 * SECTOR_SIZE:111 * SECTOR_SIZE + 4] = b"EFGH"
        logical_volume = {
            "logical_block_size": SECTOR_SIZE,
            "partition_maps": [{"kind": "type-1-physical", "partition_number": 0}],
        }
        partitions = [{"partition_number": 0, "partition_start_sector": 100, "partition_length_sectors": 400}]
        root_icb = {"location_block": 3}
        root_entry = {
            "allocation_descriptor_type": 2,
            "information_length": 8,
            "allocation_descriptors": [
                {"extent_type": 0, "type": "extended", "length_bytes": 8,
                 "recorded_length_bytes": 8, "information_length_bytes": 4,
                 "location_block": 10, "partition_reference": 0},
                {"extent_type": 0, "type": "extended", "length_bytes": 4,
                 "recorded_length_bytes": 4, "information_length_bytes": 4,
                 "location_block": 11, "partition_reference": 0},
            ],
        }
        chunks, warnings = _read_root_directory_extents(
            io.BytesIO(image), 600, logical_volume, partitions, root_icb, root_entry
        )
        self.assertEqual(chunks, [(10, b"ABCD"), (11, b"EFGH")])
        self.assertEqual(warnings, [])


    def test_extracts_extended_file_extents_without_recorded_padding(self):
        image = bytearray(SECTOR_SIZE * 600)
        vrs = memoryview(image)[16 * SECTOR_SIZE:19 * SECTOR_SIZE]
        vrs[1:6] = b"BEA01"
        vrs[SECTOR_SIZE + 1:SECTOR_SIZE + 6] = b"NSR03"
        vrs[2 * SECTOR_SIZE + 1:2 * SECTOR_SIZE + 6] = b"TEA01"
        image[256 * SECTOR_SIZE:257 * SECTOR_SIZE] = make_udf_anchor()
        for index, tag_id in enumerate((1, 5, 6, 8)):
            sector = 300 + index
            image[sector * SECTOR_SIZE:(sector + 1) * SECTOR_SIZE] = make_vds_descriptor(tag_id, sector)
        image[402 * SECTOR_SIZE:403 * SECTOR_SIZE] = make_file_set_descriptor()
        directory_data = make_file_identifier_descriptor("EXTENDED.TXT", 0, 6)
        image[403 * SECTOR_SIZE:404 * SECTOR_SIZE] = make_root_file_entry(len(directory_data))
        image[404 * SECTOR_SIZE:404 * SECTOR_SIZE + len(directory_data)] = directory_data
        file_entry = bytearray(SECTOR_SIZE)
        file_entry[25] = 5
        struct.pack_into("<H", file_entry, 30, 2)
        struct.pack_into("<Q", file_entry, 56, 8)
        struct.pack_into("<Q", file_entry, 64, 2)
        struct.pack_into("<I", file_entry, 168, 0)
        struct.pack_into("<I", file_entry, 172, 40)
        struct.pack_into("<IIIIH", file_entry, 176, 8, 8, 4, 7, 0)
        struct.pack_into("<IIIIH", file_entry, 196, 4, 4, 4, 8, 0)
        set_tag(file_entry, 261, 6, 200)
        image[406 * SECTOR_SIZE:407 * SECTOR_SIZE] = file_entry
        image[407 * SECTOR_SIZE:407 * SECTOR_SIZE + 8] = b"ABCDPAD!"
        image[408 * SECTOR_SIZE:408 * SECTOR_SIZE + 4] = b"EFGH"
        from app.iso_inspect import extract_disc_file
        payload, filename = extract_disc_file(io.BytesIO(image), "EXTENDED.TXT")
        self.assertEqual(payload, b"ABCDEFGH")
        self.assertEqual(filename, "EXTENDED.TXT")


if __name__ == "__main__":
    unittest.main()
