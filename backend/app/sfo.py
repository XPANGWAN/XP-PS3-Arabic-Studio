"""Bounds-checked, read-only parser for PlayStation PARAM.SFO files."""
from __future__ import annotations

import base64
import binascii
import struct
from typing import Any

MAGIC = b"\x00PSF"
MAX_ENTRIES = 4096
MAX_FILE_SIZE = 4 * 1024 * 1024


class SFOFormatError(ValueError):
    pass


def parse_sfo(data: bytes) -> dict[str, Any]:
    if len(data) < 20:
        raise SFOFormatError("File is too small to contain a PARAM.SFO header")
    if len(data) > MAX_FILE_SIZE:
        raise SFOFormatError("PARAM.SFO exceeds the 4 MiB safety limit")
    if data[:4] != MAGIC:
        raise SFOFormatError("Invalid PARAM.SFO magic signature")

    version, key_offset, data_offset, count = struct.unpack_from("<IIII", data, 4)
    if count > MAX_ENTRIES:
        raise SFOFormatError("Entry count exceeds the safety limit")

    entries_start = 20
    entries_end = entries_start + count * 16
    if entries_end > len(data):
        raise SFOFormatError("Entry table extends beyond end of file")
    if not (entries_end <= key_offset <= data_offset <= len(data)):
        raise SFOFormatError("Invalid key/data table offsets")

    parsed: dict[str, Any] = {}
    records: list[dict[str, Any]] = []
    for index in range(count):
        key_rel, fmt, value_len, value_max, value_rel = struct.unpack_from(
            "<HHIII", data, entries_start + index * 16
        )
        key_pos = key_offset + key_rel
        if key_pos < key_offset or key_pos >= data_offset:
            raise SFOFormatError(f"Entry {index}: key offset is outside key table")
        key_end = data.find(b"\x00", key_pos, data_offset)
        if key_end < 0:
            raise SFOFormatError(f"Entry {index}: key is not null-terminated")
        try:
            key = data[key_pos:key_end].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SFOFormatError(f"Entry {index}: key is not valid UTF-8") from exc
        if not key:
            raise SFOFormatError(f"Entry {index}: empty key")
        if key in parsed:
            raise SFOFormatError(f"Duplicate PARAM.SFO key: {key}")

        value_pos = data_offset + value_rel
        value_end = value_pos + value_len
        if value_pos < data_offset or value_end > len(data) or value_len > value_max:
            raise SFOFormatError(f"Entry {index} ({key}): value exceeds data table")
        raw = data[value_pos:value_end]

        if fmt == 0x0204:
            value = raw.rstrip(b"\x00").decode("utf-8", errors="replace")
            kind = "string"
        elif fmt == 0x0402:
            if len(raw) != 4:
                raise SFOFormatError(f"Entry {index} ({key}): integer must be 4 bytes")
            value = struct.unpack("<I", raw)[0]
            kind = "integer"
        elif fmt == 0x0404:
            value = base64.b64encode(raw).decode("ascii")
            kind = "binary-base64"
        else:
            value = base64.b64encode(raw).decode("ascii")
            kind = f"unknown-0x{fmt:04x}-base64"

        parsed[key] = value
        records.append({
            "key": key,
            "type": kind,
            "length": value_len,
            "max_length": value_max,
            "value": value,
        })

    return {
        "version": f"0x{version:08x}",
        "entry_count": count,
        "values": parsed,
        "entries": records,
    }


def decode_sfo_base64(value: str) -> bytes:
    max_encoded = ((MAX_FILE_SIZE + 2) // 3) * 4
    if len(value) > max_encoded:
        raise SFOFormatError("Encoded PARAM.SFO exceeds the 4 MiB safety limit")
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SFOFormatError("content_base64 is not valid Base64") from exc
    if len(raw) > MAX_FILE_SIZE:
        raise SFOFormatError("PARAM.SFO exceeds the 4 MiB safety limit")
    return raw
