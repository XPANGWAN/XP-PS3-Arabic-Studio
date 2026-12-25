"""Read-only discovery of ISO-9660 and UDF volume descriptors.

This is deliberately not a filesystem extractor. It reads only fixed-size
sectors needed to identify volume recognition strings and descriptor headers.
"""
from __future__ import annotations

import struct
from typing import BinaryIO

SECTOR_SIZE = 2048
MAX_DESCRIPTOR_SECTORS = 32


class DiscImageError(ValueError):
    pass


def _read_sector(stream: BinaryIO, sector: int, total_sectors: int) -> bytes | None:
    if sector < 0 or sector >= total_sectors:
        return None
    stream.seek(sector * SECTOR_SIZE)
    block = stream.read(SECTOR_SIZE)
    return block if len(block) == SECTOR_SIZE else None


def _udf_crc16(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def _descriptor_tag(sector: bytes) -> dict | None:
    if len(sector) != SECTOR_SIZE:
        return None
    tag_id, version, checksum, reserved, serial, crc, crc_len, location = struct.unpack_from(
        "<HHBBHHHI", sector, 0
    )
    calculated_checksum = (sum(sector[:4]) + sum(sector[5:16])) & 0xFF
    if checksum != calculated_checksum:
        return {"valid": False, "reason": "tag-checksum"}
    if crc_len > SECTOR_SIZE - 16:
        return {"valid": False, "reason": "descriptor-crc-length"}
    crc_valid = _udf_crc16(sector[16:16 + crc_len]) == crc
    return {
        "valid": True,
        "tag_id": tag_id,
        "version": version,
        "serial": serial,
        "location": location,
        "descriptor_crc_valid": crc_valid,
        "descriptor_crc_length": crc_len,
    }


def inspect_disc_image(stream: BinaryIO) -> dict:
    """Inspect a seekable image stream without loading the full image into RAM."""
    try:
        current = stream.tell()
        stream.seek(0, 2)
        size = stream.tell()
        stream.seek(current)
    except (AttributeError, OSError) as exc:
        raise DiscImageError("Disc image input must be a seekable binary stream") from exc

    if size < SECTOR_SIZE * 17:
        raise DiscImageError("Image is too small for standard volume descriptor locations")
    total_sectors = size // SECTOR_SIZE
    result = {
        "sector_size": SECTOR_SIZE,
        "image_bytes": size,
        "complete_sectors": total_sectors,
        "trailing_bytes": size % SECTOR_SIZE,
        "iso9660": None,
        "udf": {
            "recognition_sequence": [],
            "anchor_descriptors": [],
        },
        "notes": [
            "Read-only descriptor discovery only.",
            "No directory traversal, file extraction, decryption, or rebuilding is performed.",
        ],
    }

    for sector_number in range(16, min(total_sectors, 16 + MAX_DESCRIPTOR_SECTORS)):
        block = _read_sector(stream, sector_number, total_sectors)
        if not block:
            continue
        identifier = block[1:6]
        if identifier == b"CD001" and block[6] == 1 and block[0] == 1:
            volume_id = block[40:72].decode("ascii", errors="replace").rstrip(" \x00")
            volume_space_le = struct.unpack_from("<I", block, 80)[0]
            logical_block_size = struct.unpack_from("<H", block, 128)[0]
            result["iso9660"] = {
                "primary_volume_descriptor_sector": sector_number,
                "volume_identifier": volume_id,
                "volume_space_size": volume_space_le,
                "logical_block_size": logical_block_size,
                "descriptor_version": block[6],
            }
        if identifier in (b"BEA01", b"NSR02", b"NSR03", b"TEA01"):
            result["udf"]["recognition_sequence"].append({
                "sector": sector_number,
                "identifier": identifier.decode("ascii"),
            })

    anchor_sectors = [256]
    if total_sectors > 257:
        anchor_sectors.append(total_sectors - 256)
    for sector_number in dict.fromkeys(anchor_sectors):
        block = _read_sector(stream, sector_number, total_sectors)
        if not block:
            continue
        tag = _descriptor_tag(block)
        if tag and tag.get("tag_id") == 2:
            main_length, main_location, reserve_length, reserve_location = struct.unpack_from(
                "<IIII", block, 16
            )
            result["udf"]["anchor_descriptors"].append({
                "sector": sector_number,
                "tag": tag,
                "main_volume_descriptor_sequence": {
                    "length_bytes": main_length,
                    "location_sector": main_location,
                },
                "reserve_volume_descriptor_sequence": {
                    "length_bytes": reserve_length,
                    "location_sector": reserve_location,
                },
            })

    identifiers = {item["identifier"] for item in result["udf"]["recognition_sequence"]}
    if "NSR02" in identifiers or "NSR03" in identifiers:
        result["udf"]["detected"] = True
        result["udf"]["revision_marker"] = "NSR03" if "NSR03" in identifiers else "NSR02"
    else:
        result["udf"]["detected"] = False
        result["udf"]["revision_marker"] = None
    result["iso9660_detected"] = result["iso9660"] is not None
    result["udf"]["anchor_found"] = bool(result["udf"]["anchor_descriptors"])
    return result
