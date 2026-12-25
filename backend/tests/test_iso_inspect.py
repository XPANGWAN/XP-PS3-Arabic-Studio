import io
import struct
import unittest

from app.iso_inspect import SECTOR_SIZE, DiscImageError, inspect_disc_image


def make_udf_anchor():
    block = bytearray(SECTOR_SIZE)
    struct.pack_into("<H", block, 0, 2)  # Anchor Volume Descriptor Pointer
    struct.pack_into("<H", block, 2, 2)
    struct.pack_into("<H", block, 6, 1)
    struct.pack_into("<H", block, 8, 0)  # empty descriptor body CRC
    struct.pack_into("<H", block, 10, 0)
    struct.pack_into("<I", block, 12, 256)
    struct.pack_into("<IIII", block, 16, 4096, 300, 0, 0)
    block[4] = (sum(block[:4]) + sum(block[5:16])) & 0xFF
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

    def test_rejects_too_small_image(self):
        with self.assertRaises(DiscImageError):
            inspect_disc_image(io.BytesIO(bytes(SECTOR_SIZE * 4)))


if __name__ == "__main__":
    unittest.main()
