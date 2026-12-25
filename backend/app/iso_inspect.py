"""Bounded ISO-9660/UDF inspection and limited read-only file extraction.

The UDF reader follows the main VDS, resolves supported Type 1 partition maps,
and lists directory entries under strict size, depth, and loop limits. Its
separate extraction helper reads only selected regular files from embedded or
recorded extents within strict file, partition, and image bounds. It does not
decrypt data or rewrite an image.
"""
from __future__ import annotations

import math
import struct
from typing import BinaryIO

SECTOR_SIZE = 2048
MAX_DESCRIPTOR_SECTORS = 32
MAX_VDS_BYTES = 4 * 1024 * 1024
MAX_VDS_DESCRIPTORS = 2048
MAX_DIRECTORY_BYTES = 4 * 1024 * 1024
MAX_DIRECTORY_ENTRIES = 10000
MAX_DIRECTORY_DEPTH = 8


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
        return {"valid": False, "reason": "tag-checksum", "tag_id": tag_id}
    if crc_len > SECTOR_SIZE - 16:
        return {"valid": False, "reason": "descriptor-crc-length", "tag_id": tag_id}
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


def _decode_dstring(value: bytes) -> str:
    if not value:
        return ""
    compression = value[-1]
    payload = value[:-1]
    if compression == 8:
        decoded = payload.decode("latin-1", errors="replace")
    elif compression == 16:
        decoded = payload.decode("utf-16-be", errors="replace")
    else:
        return ""
    return decoded.rstrip(" \x00")


def _parse_udf_descriptor(block: bytes, sector_number: int) -> dict:
    tag = _descriptor_tag(block)
    record = {"sector": sector_number, "tag": tag}
    if not tag or not tag.get("valid"):
        record["kind"] = "invalid"
        return record
    if not tag["descriptor_crc_valid"]:
        record["kind"] = "invalid"
        record["reason"] = "descriptor-crc"
        return record
    if tag["location"] != sector_number:
        record["kind"] = "invalid"
        record["reason"] = "tag-location-mismatch"
        return record

    tag_id = tag["tag_id"]
    if tag_id == 1:  # Primary Volume Descriptor
        record.update({
            "kind": "primary-volume-descriptor",
            "volume_identifier": _decode_dstring(block[24:56]),
            "volume_sequence_number": struct.unpack_from("<H", block, 56)[0],
            "primary_volume_descriptor_number": struct.unpack_from("<I", block, 20)[0],
        })
    elif tag_id == 5:  # Partition Descriptor
        record.update({
            "kind": "partition-descriptor",
            "partition_number": struct.unpack_from("<H", block, 22)[0],
            "partition_start_sector": struct.unpack_from("<I", block, 188)[0],
            "partition_length_sectors": struct.unpack_from("<I", block, 192)[0],
        })
    elif tag_id == 6:  # Logical Volume Descriptor
        extent_length, extent_location, partition_reference = struct.unpack_from("<IIH", block, 248)
        map_table_length = struct.unpack_from("<I", block, 264)[0]
        map_count = struct.unpack_from("<I", block, 268)[0]
        partition_maps = []
        map_start = 440
        map_end = map_start + map_table_length
        cursor = map_start
        if map_end <= SECTOR_SIZE and map_count <= map_table_length // 2:
            cursor = map_start
            for map_index in range(map_count):
                if cursor + 2 > map_end:
                    break
                map_type, map_length = block[cursor], block[cursor + 1]
                if map_length < 2 or cursor + map_length > map_end:
                    break
                item = {"index": map_index, "type": map_type, "length": map_length}
                if map_type == 1 and map_length == 6:
                    volume_sequence, partition_number = struct.unpack_from("<HH", block, cursor + 2)
                    item.update({
                        "kind": "type-1-physical",
                        "volume_sequence_number": volume_sequence,
                        "partition_number": partition_number,
                    })
                else:
                    item["kind"] = "unsupported"
                partition_maps.append(item)
                cursor += map_length
        record.update({
            "kind": "logical-volume-descriptor",
            "logical_volume_identifier": _decode_dstring(block[84:212]),
            "logical_block_size": struct.unpack_from("<I", block, 212)[0],
            "file_set_descriptor_sequence": {
                "length_bytes": extent_length & 0x3FFFFFFF,
                "extent_type": extent_length >> 30,
                "location_block": extent_location,
                "partition_reference": partition_reference,
            },
            "partition_maps": partition_maps,
            "partition_map_table_valid": map_end <= SECTOR_SIZE and cursor == map_end if map_table_length else map_count == 0,
        })
    elif tag_id == 8:
        record["kind"] = "terminating-descriptor"
    else:
        record["kind"] = "other-descriptor"
    return record


def _inspect_vds(stream: BinaryIO, total_sectors: int, extent: dict) -> dict:
    length = extent["length_bytes"]
    location = extent["location_sector"]
    result = {
        "length_bytes": length,
        "location_sector": location,
        "descriptors": [],
        "complete": False,
        "warnings": [],
    }
    if length <= 0 or length > MAX_VDS_BYTES:
        result["warnings"].append("VDS extent length is zero or exceeds the 4 MiB safety limit")
        return result
    sector_count = math.ceil(length / SECTOR_SIZE)
    if location < 0 or location + sector_count > total_sectors:
        result["warnings"].append("VDS extent points outside the available image sectors")
        return result

    for offset in range(min(sector_count, MAX_VDS_DESCRIPTORS)):
        sector_number = location + offset
        block = _read_sector(stream, sector_number, total_sectors)
        if block is None:
            result["warnings"].append("VDS ended before a complete sector could be read")
            break
        descriptor = _parse_udf_descriptor(block, sector_number)
        result["descriptors"].append(descriptor)
        if descriptor.get("kind") == "terminating-descriptor":
            result["complete"] = True
            break
    else:
        if sector_count > MAX_VDS_DESCRIPTORS:
            result["warnings"].append("VDS descriptor count reached the safety limit")
    if not result["complete"]:
        result["warnings"].append("No valid terminating descriptor was found in the scanned VDS")
    return result



def _inspect_file_set_descriptor(
    stream: BinaryIO,
    total_sectors: int,
    logical_volume: dict,
    partitions: list[dict],
) -> dict:
    extent = logical_volume["file_set_descriptor_sequence"]
    result = {"status": "not-read", "warnings": []}
    if extent["extent_type"] != 0:
        result["status"] = "unsupported-extent-type"
        result["warnings"].append("File Set Descriptor extent is not recorded as a normal extent")
        return result
    length = extent["length_bytes"]
    if length < 512 or length > MAX_VDS_BYTES:
        result["status"] = "invalid-extent-length"
        result["warnings"].append("File Set Descriptor extent length is outside the supported bounds")
        return result
    if logical_volume["logical_block_size"] != SECTOR_SIZE:
        result["status"] = "unsupported-logical-block-size"
        result["warnings"].append("Only 2048-byte UDF logical blocks are currently supported")
        return result

    map_index = extent["partition_reference"]
    maps = logical_volume.get("partition_maps", [])
    if map_index >= len(maps):
        result["status"] = "unresolved-partition-map"
        result["warnings"].append("File Set Descriptor references a missing partition map")
        return result
    partition_map = maps[map_index]
    if partition_map.get("kind") != "type-1-physical":
        result["status"] = "unsupported-partition-map"
        result["warnings"].append("File Set Descriptor partition map is not a supported Type 1 map")
        return result
    partition = next(
        (item for item in partitions
         if item["partition_number"] == partition_map["partition_number"]),
        None,
    )
    if partition is None:
        result["status"] = "unresolved-partition"
        result["warnings"].append("No Partition Descriptor matches the File Set Descriptor map")
        return result

    location = extent["location_block"]
    partition_length = partition["partition_length_sectors"]
    if location >= partition_length:
        result["status"] = "extent-outside-partition"
        result["warnings"].append("File Set Descriptor location exceeds its partition")
        return result
    physical_sector = partition["partition_start_sector"] + location
    if physical_sector >= total_sectors or physical_sector + math.ceil(length / SECTOR_SIZE) > total_sectors:
        result["status"] = "extent-outside-image"
        result["warnings"].append("File Set Descriptor extent points outside the image")
        return result
    if location + math.ceil(length / SECTOR_SIZE) > partition_length:
        result["status"] = "extent-outside-partition"
        result["warnings"].append("File Set Descriptor extent crosses the partition boundary")
        return result

    block = _read_sector(stream, physical_sector, total_sectors)
    if block is None:
        result["status"] = "short-read"
        result["warnings"].append("File Set Descriptor sector could not be read completely")
        return result
    tag = _descriptor_tag(block)
    if not tag or not tag.get("valid") or tag.get("tag_id") != 256:
        result["status"] = "invalid-descriptor-tag"
        result["warnings"].append("Expected a valid File Set Descriptor tag (256)")
        return result
    if not tag.get("descriptor_crc_valid"):
        result["status"] = "invalid-descriptor-crc"
        result["warnings"].append("File Set Descriptor CRC validation failed")
        return result
    if tag.get("location") != location:
        result["status"] = "tag-location-mismatch"
        result["warnings"].append("File Set Descriptor tag location does not match its logical block")
        return result

    root_length, root_location, root_partition_ref = struct.unpack_from("<IIH", block, 400)
    result.update({
        "status": "parsed",
        "physical_sector": physical_sector,
        "logical_block": location,
        "file_set_number": struct.unpack_from("<I", block, 40)[0],
        "file_set_descriptor_number": struct.unpack_from("<I", block, 44)[0],
        "file_set_identifier": _decode_dstring(block[304:336]),
        "root_directory_icb": {
            "length_bytes": root_length & 0x3FFFFFFF,
            "extent_type": root_length >> 30,
            "location_block": root_location,
            "partition_reference": root_partition_ref,
        },
    })
    return result



def _inspect_root_file_entry(
    stream: BinaryIO,
    total_sectors: int,
    logical_volume: dict,
    partitions: list[dict],
    root_icb: dict,
) -> dict:
    result = {"status": "not-read", "warnings": [], "allocation_descriptors": []}
    if root_icb["extent_type"] != 0:
        result["status"] = "unsupported-extent-type"
        result["warnings"].append("Root directory ICB is not a normal recorded extent")
        return result
    if root_icb["length_bytes"] < SECTOR_SIZE or root_icb["length_bytes"] > MAX_VDS_BYTES:
        result["status"] = "invalid-extent-length"
        result["warnings"].append("Root directory ICB extent length is outside supported bounds")
        return result
    if logical_volume["logical_block_size"] != SECTOR_SIZE:
        result["status"] = "unsupported-logical-block-size"
        result["warnings"].append("Only 2048-byte logical blocks are currently supported")
        return result

    map_index = root_icb["partition_reference"]
    maps = logical_volume.get("partition_maps", [])
    if map_index >= len(maps) or maps[map_index].get("kind") != "type-1-physical":
        result["status"] = "unsupported-partition-map"
        result["warnings"].append("Root directory ICB does not resolve through a Type 1 partition map")
        return result
    partition_number = maps[map_index]["partition_number"]
    partition = next((item for item in partitions if item["partition_number"] == partition_number), None)
    if partition is None:
        result["status"] = "unresolved-partition"
        result["warnings"].append("No Partition Descriptor matches the root directory ICB")
        return result

    location = root_icb["location_block"]
    if location >= partition["partition_length_sectors"]:
        result["status"] = "extent-outside-partition"
        result["warnings"].append("Root directory ICB location exceeds its partition")
        return result
    physical_sector = partition["partition_start_sector"] + location
    if physical_sector >= total_sectors:
        result["status"] = "extent-outside-image"
        result["warnings"].append("Root directory ICB points outside the image")
        return result

    block = _read_sector(stream, physical_sector, total_sectors)
    if block is None:
        result["status"] = "short-read"
        result["warnings"].append("Root directory ICB sector could not be read")
        return result
    tag = _descriptor_tag(block)
    if not tag or not tag.get("valid") or tag.get("tag_id") not in (261, 266):
        result["status"] = "invalid-file-entry-tag"
        result["warnings"].append("Root directory ICB is not a valid File Entry or Extended File Entry")
        return result
    if not tag.get("descriptor_crc_valid"):
        result["status"] = "invalid-descriptor-crc"
        result["warnings"].append("Root directory File Entry CRC validation failed")
        return result
    if tag.get("location") != location:
        result["status"] = "tag-location-mismatch"
        result["warnings"].append("Root directory File Entry tag location does not match its logical block")
        return result

    is_extended = tag["tag_id"] == 266
    ea_length_offset, ad_length_offset, data_start = (208, 212, 216) if is_extended else (168, 172, 176)
    information_length = struct.unpack_from("<Q", block, 56)[0]
    logical_blocks_recorded = struct.unpack_from("<Q", block, 72 if is_extended else 64)[0]
    ea_length = struct.unpack_from("<I", block, ea_length_offset)[0]
    ad_length = struct.unpack_from("<I", block, ad_length_offset)[0]
    flags = struct.unpack_from("<H", block, 30)[0]
    allocation_type = flags & 0x7
    if data_start + ea_length + ad_length > SECTOR_SIZE:
        result["status"] = "descriptor-fields-out-of-bounds"
        result["warnings"].append("Extended attributes and allocation descriptors exceed the descriptor block")
        return result

    result.update({
        "status": "parsed",
        "kind": "extended-file-entry" if is_extended else "file-entry",
        "physical_sector": physical_sector,
        "logical_block": location,
        "file_type": block[25],
        "information_length": information_length,
        "logical_blocks_recorded": logical_blocks_recorded,
        "allocation_descriptor_type": allocation_type,
        "extended_attributes_length": ea_length,
        "allocation_descriptors_length": ad_length,
    })

    if allocation_type == 3:
        if information_length > ad_length:
            result["status"] = "invalid-embedded-data-length"
            result["warnings"].append("Embedded information length exceeds its allocation descriptor area")
            return result
        result["embedded_data_length"] = information_length
        result["_embedded_data"] = bytes(block[data_start + ea_length:data_start + ea_length + information_length])
        result["allocation_descriptor_count"] = 0
        return result

    descriptor_sizes = {0: 8, 1: 16, 2: 20}
    descriptor_size = descriptor_sizes.get(allocation_type)
    if descriptor_size is None or ad_length % descriptor_size:
        result["status"] = "unsupported-allocation-descriptor-type"
        result["warnings"].append("Allocation descriptor type or table length is unsupported")
        return result
    count = ad_length // descriptor_size
    if count > 1024:
        result["status"] = "allocation-descriptor-limit"
        result["warnings"].append("Allocation descriptor count exceeds the safety limit")
        return result

    cursor = data_start + ea_length
    for index in range(count):
        if allocation_type == 0:  # Short Allocation Descriptor
            extent_word, extent_location = struct.unpack_from("<II", block, cursor)
            partition_ref = map_index
            descriptor = {"type": "short", "length_bytes": extent_word & 0x3FFFFFFF,
                          "extent_type": extent_word >> 30, "location_block": extent_location,
                          "partition_reference": partition_ref}
        elif allocation_type == 1:  # Long Allocation Descriptor
            extent_word, extent_location, partition_ref = struct.unpack_from("<IIH", block, cursor)
            descriptor = {"type": "long", "length_bytes": extent_word & 0x3FFFFFFF,
                          "extent_type": extent_word >> 30, "location_block": extent_location,
                          "partition_reference": partition_ref}
        else:  # Extended Allocation Descriptor
            extent_word, recorded_length, information_length_ad, extent_location, partition_ref = struct.unpack_from(
                "<IIIIH", block, cursor
            )
            descriptor = {"type": "extended", "length_bytes": extent_word & 0x3FFFFFFF,
                          "extent_type": extent_word >> 30, "recorded_length_bytes": recorded_length,
                          "information_length_bytes": information_length_ad,
                          "location_block": extent_location, "partition_reference": partition_ref}
        descriptor["index"] = index
        result["allocation_descriptors"].append(descriptor)
        cursor += descriptor_size
    result["allocation_descriptor_count"] = count
    return result



def _decode_cs0_identifier(value: bytes) -> str:
    if not value:
        return ""
    compression, payload = value[0], value[1:]
    if compression == 8:
        return payload.decode("latin-1", errors="replace")
    if compression == 16:
        return payload.decode("utf-16-be", errors="replace")
    return ""


def _read_root_directory_extents(
    stream: BinaryIO,
    total_sectors: int,
    logical_volume: dict,
    partitions: list[dict],
    root_icb: dict,
    root_entry: dict,
) -> tuple[list[tuple[int, bytes]], list[str]]:
    chunks = []
    warnings = []
    if root_entry.get("allocation_descriptor_type") == 3:
        embedded = root_entry.get("_embedded_data", b"")
        if embedded:
            chunks.append((root_icb["location_block"], embedded))
        return chunks, warnings
    if root_entry.get("allocation_descriptor_type") not in (0, 1, 2):
        warnings.append("Directory allocation descriptor format is not supported for reading")
        return chunks, warnings
    remaining = root_entry.get("information_length", 0)
    if remaining > MAX_DIRECTORY_BYTES:
        warnings.append("Directory information length exceeds the 4 MiB safety limit")
        return chunks, warnings

    for descriptor in root_entry.get("allocation_descriptors", []):
        if remaining <= 0:
            break
        if descriptor["extent_type"] != 0:
            warnings.append("A directory extent is not recorded; it was not read")
            continue
        available = descriptor["length_bytes"]
        if descriptor.get("type") == "extended":
            recorded = descriptor.get("recorded_length_bytes", 0)
            information = descriptor.get("information_length_bytes", 0)
            if recorded > available or information > recorded:
                warnings.append("An extended directory extent has inconsistent recorded lengths")
                continue
            # Only Information Length bytes belong to the file; Recorded
            # Length may also include recorded padding beyond that payload.
            available = information
        length = min(available, remaining)
        if length <= 0:
            continue
        map_index = descriptor["partition_reference"]
        maps = logical_volume.get("partition_maps", [])
        if map_index >= len(maps) or maps[map_index].get("kind") != "type-1-physical":
            warnings.append("A directory extent references an unsupported partition map")
            continue
        partition_number = maps[map_index]["partition_number"]
        partition = next((item for item in partitions if item["partition_number"] == partition_number), None)
        if partition is None:
            warnings.append("A directory extent references an unresolved partition")
            continue
        location = descriptor["location_block"]
        blocks = math.ceil(length / SECTOR_SIZE)
        if location + blocks > partition["partition_length_sectors"]:
            warnings.append("A directory extent crosses its partition boundary")
            continue
        physical_sector = partition["partition_start_sector"] + location
        if physical_sector + blocks > total_sectors:
            warnings.append("A directory extent points outside the image")
            continue
        stream.seek(physical_sector * SECTOR_SIZE)
        data = stream.read(length)
        if len(data) != length:
            warnings.append("A directory extent could not be read completely")
            continue
        chunks.append((location, data))
        remaining -= length
    if remaining > 0:
        warnings.append("The available recorded extents do not cover the directory information length")
    return chunks, warnings


def _parse_file_identifier_descriptors(chunks: list[tuple[int, bytes]]) -> tuple[list[dict], list[str]]:
    entries = []
    warnings = []
    for base_block, data in chunks:
        offset = 0
        while offset < len(data):
            block_offset = offset % SECTOR_SIZE
            block_remaining = SECTOR_SIZE - block_offset
            if block_remaining < 38:
                offset += block_remaining
                continue
            if not any(data[offset:offset + block_remaining]):
                offset += block_remaining
                continue
            padded = bytearray(SECTOR_SIZE)
            sample = data[offset:offset + min(SECTOR_SIZE, len(data) - offset)]
            padded[:len(sample)] = sample
            tag = _descriptor_tag(bytes(padded))
            if not tag or not tag.get("valid") or tag.get("tag_id") != 257:
                warnings.append("Directory stream contains an invalid or unexpected descriptor")
                break
            descriptor_length = 16 + tag["descriptor_crc_length"]
            if descriptor_length < 38 or descriptor_length > block_remaining:
                warnings.append("File Identifier Descriptor length is outside its logical block")
                break
            if len(sample) < descriptor_length:
                warnings.append("File Identifier Descriptor is truncated at the end of the directory data")
                break
            if not tag.get("descriptor_crc_valid"):
                warnings.append("A File Identifier Descriptor failed CRC validation")
                offset += (descriptor_length + 3) & ~3
                continue
            expected_location = base_block + (offset // SECTOR_SIZE)
            if tag.get("location") != expected_location:
                warnings.append("A File Identifier Descriptor has a mismatched tag location")
                offset += (descriptor_length + 3) & ~3
                continue
            file_version = struct.unpack_from("<H", padded, 16)[0]
            characteristics = padded[18]
            identifier_length = padded[19]
            icb_length, icb_location, icb_partition = struct.unpack_from("<IIH", padded, 20)
            implementation_length = struct.unpack_from("<H", padded, 36)[0]
            identifier_start = 38 + implementation_length
            if identifier_start + identifier_length > descriptor_length:
                warnings.append("File Identifier Descriptor name exceeds its declared length")
                break
            identifier = bytes(padded[identifier_start:identifier_start + identifier_length])
            entries.append({
                "name": _decode_cs0_identifier(identifier),
                "file_version": file_version,
                "characteristics": characteristics,
                "is_directory": bool(characteristics & 0x02),
                "is_deleted": bool(characteristics & 0x04),
                "is_parent": bool(characteristics & 0x08),
                "icb": {
                    "length_bytes": icb_length & 0x3FFFFFFF,
                    "extent_type": icb_length >> 30,
                    "location_block": icb_location,
                    "partition_reference": icb_partition,
                },
            })
            if len(entries) >= MAX_DIRECTORY_ENTRIES:
                warnings.append("Directory entry count reached the 10,000-entry safety limit")
                return entries, warnings
            offset += (descriptor_length + 3) & ~3
    return entries, warnings



def _walk_directory(
    stream: BinaryIO,
    total_sectors: int,
    logical_volume: dict,
    partitions: list[dict],
    directory_icb: dict,
    directory_entry: dict,
    depth: int,
    visited: set[tuple[int, int]],
    budget: list[int],
) -> tuple[list[dict], list[str]]:
    key = (directory_icb["partition_reference"], directory_icb["location_block"])
    if key in visited:
        return [], ["Directory ICB loop detected; repeated directory was not traversed"]
    visited.add(key)
    if depth > MAX_DIRECTORY_DEPTH:
        return [], ["Directory nesting depth exceeded the safety limit"]

    chunks, warnings = _read_root_directory_extents(
        stream, total_sectors, logical_volume, partitions, directory_icb, directory_entry
    )
    entries, parse_warnings = _parse_file_identifier_descriptors(chunks)
    warnings.extend(parse_warnings)
    available = max(0, MAX_DIRECTORY_ENTRIES - budget[0])
    if len(entries) > available:
        entries = entries[:available]
        warnings.append("Total directory entry count reached the 10,000-entry safety limit")
    for item in entries:
        budget[0] += 1
        if item["is_deleted"] or item["is_parent"]:
            continue
        child_icb = item["icb"]
        child_entry = _inspect_root_file_entry(
            stream, total_sectors, logical_volume, partitions, child_icb
        )
        item["child_file_entry_status"] = child_entry.get("status")
        if child_entry.get("status") != "parsed":
            item["child_warnings"] = child_entry.get("warnings", [])
            continue
        item["file_entry"] = {
            "kind": child_entry["kind"],
            "file_type": child_entry["file_type"],
            "information_length": child_entry["information_length"],
            "logical_blocks_recorded": child_entry["logical_blocks_recorded"],
            "allocation_descriptor_type": child_entry["allocation_descriptor_type"],
        }
        if not item["is_directory"]:
            continue
        if child_entry.get("file_type") != 4:
            item["child_file_entry_status"] = "not-a-directory"
            continue
        child_entries, child_warnings = _walk_directory(
            stream, total_sectors, logical_volume, partitions, child_icb, child_entry,
            depth + 1, visited, budget
        )
        item["children"] = child_entries
        if child_warnings:
            item["child_warnings"] = child_warnings
    return entries, warnings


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
            "main_volume_descriptor_sequence": None,
        },
        "notes": [
            "Read-only descriptor discovery only.",
            "Directory listing is bounded and read-only; no file extraction, decryption, or rebuilding is performed.",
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
        if (tag and tag.get("tag_id") == 2 and tag.get("valid")
                and tag.get("descriptor_crc_valid") and tag.get("location") == sector_number):
            main_length, main_location, reserve_length, reserve_location = struct.unpack_from(
                "<IIII", block, 16
            )
            anchor = {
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
            }
            result["udf"]["anchor_descriptors"].append(anchor)

    identifiers = {item["identifier"] for item in result["udf"]["recognition_sequence"]}
    if "NSR02" in identifiers or "NSR03" in identifiers:
        result["udf"]["detected"] = True
        result["udf"]["revision_marker"] = "NSR03" if "NSR03" in identifiers else "NSR02"
    else:
        result["udf"]["detected"] = False
        result["udf"]["revision_marker"] = None
    result["iso9660_detected"] = result["iso9660"] is not None
    result["udf"]["anchor_found"] = bool(result["udf"]["anchor_descriptors"])

    if result["udf"]["anchor_descriptors"]:
        main_extent = result["udf"]["anchor_descriptors"][0]["main_volume_descriptor_sequence"]
        vds = _inspect_vds(stream, total_sectors, main_extent)
        result["udf"]["main_volume_descriptor_sequence"] = vds
        valid = [item for item in vds["descriptors"] if item.get("kind") != "invalid"]
        result["udf"]["primary_volume_descriptors"] = [
            {key: item[key] for key in ("sector", "volume_identifier", "volume_sequence_number", "primary_volume_descriptor_number")}
            for item in valid if item.get("kind") == "primary-volume-descriptor"
        ]
        result["udf"]["partition_descriptors"] = [
            {key: item[key] for key in ("sector", "partition_number", "partition_start_sector", "partition_length_sectors")}
            for item in valid if item.get("kind") == "partition-descriptor"
        ]
        result["udf"]["logical_volume_descriptors"] = [
            {key: item[key] for key in ("sector", "logical_volume_identifier", "logical_block_size", "file_set_descriptor_sequence", "partition_maps", "partition_map_table_valid")}
            for item in valid if item.get("kind") == "logical-volume-descriptor"
        ]
        if result["udf"]["logical_volume_descriptors"]:
            logical_volume = result["udf"]["logical_volume_descriptors"][0]
            result["udf"]["file_set_descriptor"] = _inspect_file_set_descriptor(
                stream, total_sectors, logical_volume, result["udf"]["partition_descriptors"]
            )
            fsd = result["udf"]["file_set_descriptor"]
            if fsd.get("status") == "parsed":
                result["udf"]["root_directory_file_entry"] = _inspect_root_file_entry(
                    stream, total_sectors, logical_volume, result["udf"]["partition_descriptors"],
                    fsd["root_directory_icb"]
                )
                root_entry = result["udf"]["root_directory_file_entry"]
                if root_entry.get("status") == "parsed":
                    entries, directory_warnings = _walk_directory(
                        stream, total_sectors, logical_volume, result["udf"]["partition_descriptors"],
                        fsd["root_directory_icb"], root_entry, 0, set(), [0]
                    )
                    root_entry["directory_entries"] = entries
                    root_entry["directory_warnings"] = directory_warnings
                    root_entry.pop("_embedded_data", None)
    return result



MAX_EXTRACTED_FILE_BYTES = 32 * 1024 * 1024


def extract_disc_file(stream: BinaryIO, requested_path: str, max_bytes: int = MAX_EXTRACTED_FILE_BYTES) -> tuple[bytes, str]:
    """Extract one recorded regular file from a supported UDF Type 1 filesystem.

    Only recorded and embedded allocation data is supported. Continuation,
    sparse, unrecorded, virtual, and metadata partition extents are rejected.
    """
    if not isinstance(requested_path, str) or not requested_path or len(requested_path) > 1024:
        raise DiscImageError("A relative file path of at most 1024 characters is required")
    if "\\" in requested_path or requested_path.startswith("/"):
        raise DiscImageError("Absolute paths and backslash separators are not accepted")
    parts = requested_path.split("/")
    if any(not part or part in (".", "..") or len(part) > 255 for part in parts):
        raise DiscImageError("The requested path contains an invalid component")
    if max_bytes <= 0 or max_bytes > MAX_EXTRACTED_FILE_BYTES:
        raise DiscImageError("Extraction limit is outside the supported 32 MiB maximum")

    inspection = inspect_disc_image(stream)
    udf = inspection.get("udf", {})
    if not udf.get("detected") or not udf.get("anchor_found"):
        raise DiscImageError("A supported UDF filesystem was not detected")
    fsd = udf.get("file_set_descriptor", {})
    root = udf.get("root_directory_file_entry", {})
    logical_volumes = udf.get("logical_volume_descriptors", [])
    partitions = udf.get("partition_descriptors", [])
    if fsd.get("status") != "parsed" or root.get("status") != "parsed" or not logical_volumes:
        raise DiscImageError("The UDF file system root could not be resolved")
    logical_volume = logical_volumes[0]
    if logical_volume.get("logical_block_size") != SECTOR_SIZE:
        raise DiscImageError("Only 2048-byte UDF logical blocks are supported")

    entries = root.get("directory_entries", [])
    selected = None
    for index, component in enumerate(parts):
        selected = next(
            (item for item in entries if item.get("name") == component
             and not item.get("is_deleted") and not item.get("is_parent")),
            None,
        )
        if selected is None:
            raise DiscImageError("The requested file path was not found")
        if index < len(parts) - 1:
            if not selected.get("is_directory"):
                raise DiscImageError("A path component is not a directory")
            entries = selected.get("children", [])
    if selected is None or selected.get("is_directory"):
        raise DiscImageError("The requested path must identify a regular file")
    if selected.get("child_file_entry_status") != "parsed":
        raise DiscImageError("The selected file entry is invalid or unsupported")

    file_entry = _inspect_root_file_entry(
        stream, inspection["complete_sectors"], logical_volume, partitions, selected["icb"]
    )
    if file_entry.get("status") != "parsed" or file_entry.get("file_type") != 5:
        raise DiscImageError("The selected UDF entry is not a supported regular file")
    information_length = file_entry.get("information_length", 0)
    if information_length > max_bytes:
        raise DiscImageError("The selected file exceeds the 32 MiB extraction limit")
    if file_entry.get("allocation_descriptor_type") == 3:
        data = file_entry.get("_embedded_data", b"")
        if len(data) != information_length:
            raise DiscImageError("Embedded file data length does not match its file entry")
        return data, parts[-1]
    if file_entry.get("allocation_descriptor_type") not in (0, 1, 2):
        raise DiscImageError("The selected file uses an unsupported allocation descriptor format")

    output = bytearray()
    remaining = information_length
    maps = logical_volume.get("partition_maps", [])
    total_sectors = inspection["complete_sectors"]
    for descriptor in file_entry.get("allocation_descriptors", []):
        if remaining <= 0:
            break
        if descriptor.get("extent_type") != 0:
            raise DiscImageError("Sparse, unrecorded, or continuation extents are not supported")
        map_index = descriptor.get("partition_reference", -1)
        if map_index < 0 or map_index >= len(maps):
            raise DiscImageError("A file extent references a missing partition map")
        partition_map = maps[map_index]
        if partition_map.get("kind") != "type-1-physical":
            raise DiscImageError("Only Type 1 physical UDF partition maps are supported")
        partition_number = partition_map.get("partition_number")
        partition = next((item for item in partitions if item.get("partition_number") == partition_number), None)
        if partition is None:
            raise DiscImageError("A file extent references an unresolved partition")
        if descriptor.get("type") == "extended":
            extent_length = descriptor.get("length_bytes", 0)
            recorded_length = descriptor.get("recorded_length_bytes", 0)
            information_length_ad = descriptor.get("information_length_bytes", 0)
            if recorded_length > extent_length or information_length_ad > recorded_length:
                raise DiscImageError("An extended allocation descriptor has inconsistent recorded lengths")
            # Do not treat recorded padding as file content.
            available = information_length_ad
        else:
            available = descriptor.get("length_bytes", 0)
        length = min(available, remaining)
        if length <= 0:
            continue
        location = descriptor.get("location_block", -1)
        blocks = math.ceil(length / SECTOR_SIZE)
        if location < 0 or location + blocks > partition["partition_length_sectors"]:
            raise DiscImageError("A file extent crosses its UDF partition boundary")
        physical_sector = partition["partition_start_sector"] + location
        if physical_sector < 0 or physical_sector + blocks > total_sectors:
            raise DiscImageError("A file extent points outside the uploaded image")
        stream.seek(physical_sector * SECTOR_SIZE)
        chunk = stream.read(length)
        if len(chunk) != length:
            raise DiscImageError("A file extent could not be read completely")
        output.extend(chunk)
        remaining -= length
    if remaining:
        raise DiscImageError("Recorded file extents do not cover the declared file length")
    return bytes(output), parts[-1]
