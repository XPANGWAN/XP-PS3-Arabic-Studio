"""Bounded, read-only PSARC extraction into a ZIP container.

This module does not modify or repack the source PSARC. It supports only the
zlib/raw PSARC variant accepted by processor.main.inspect_psarc_archive.
"""
from __future__ import annotations

import json
import struct
import zipfile
from pathlib import Path
from typing import Any

from main import (
    MAX_PSARC_BLOCK_SIZE,
    MAX_PSARC_ENTRIES,
    MAX_PSARC_MANIFEST_BYTES,
    _read_psarc_entry,
    inspect_psarc_archive,
)

MAX_PSARC_EXTRACT_FILE_BYTES = 512 * 1024 * 1024
MAX_PSARC_EXTRACT_TOTAL_BYTES = 8 * 1024 * 1024 * 1024


def extract_psarc_to_zip(source: Path, destination: Path) -> dict[str, Any]:
    """Extract validated PSARC entries to a ZIP, preserving original file IDs.

    The source archive is opened read-only. ZIP paths are derived from the
    already validated manifest, and per-file/aggregate expansion is bounded.
    """
    report = inspect_psarc_archive(source)
    if report["files_truncated"]:
        raise ValueError("PSARC has more entries than the current bounded extraction manifest supports")
    archive_size = source.stat().st_size
    with source.open("rb") as stream:
        header = stream.read(32)
        version = int.from_bytes(header[4:8], "big")
        compression = header[8:12].decode("ascii", "replace")
        toc_length, entry_size, entry_count, block_size, flags = struct.unpack(">IIIII", header[12:32])
        if version != 0x00010004 or entry_size != 30:
            raise ValueError("Unsupported PSARC header layout")
        if entry_count < 1 or entry_count > MAX_PSARC_ENTRIES:
            raise ValueError("PSARC entry count is outside the supported limit")
        if block_size < 1 or block_size > MAX_PSARC_BLOCK_SIZE:
            raise ValueError("PSARC block size is outside the supported limit")
        table_bytes = entry_count * entry_size
        if toc_length < 32 + table_bytes or toc_length > archive_size:
            raise ValueError("PSARC TOC length is invalid")
        toc = stream.read(toc_length - 32)
        block_data = toc[table_bytes:]
        if len(block_data) % 2:
            raise ValueError("PSARC block-size table is malformed")
        block_sizes = [
            int.from_bytes(block_data[i:i + 2], "big")
            for i in range(0, len(block_data), 2)
        ]
        entries = []
        for index in range(entry_count):
            raw = toc[index * entry_size:(index + 1) * entry_size]
            entries.append({
                "index": index,
                "name_digest": raw[:16],
                "block_index": int.from_bytes(raw[16:20], "big"),
                "length": int.from_bytes(raw[20:25], "big"),
                "offset": int.from_bytes(raw[25:30], "big"),
            })

        manifest = _read_psarc_entry(
            stream, entries[0], block_sizes, block_size, archive_size,
            compression, MAX_PSARC_MANIFEST_BYTES,
        )
        names = manifest.decode("utf-8-sig").replace("\\", "/").replace("\r\\n", "\\n").replace("\r", "\\n").split("\\n")
        while names and names[-1] == "":
            names.pop()
        if len(names) != len(entries) - 1 or len(names) != report["entry_count"]:
            raise ValueError("PSARC manifest changed between validation and extraction")

        total = 0
        extracted = []
        destination.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as output:
            for file_id, (entry, row, manifest_name) in enumerate(zip(entries[1:], report["files"], names)):
                # The report is intentionally capped; do not silently omit entries.
                if file_id >= len(report["files"]):
                    raise ValueError("PSARC contains more entries than the extraction index can safely represent")
                if row["file_id"] != file_id or row["path"] != (manifest_name.lstrip("/") if flags & 0x02 else manifest_name):
                    raise ValueError("PSARC manifest order does not match its validated file index")
                length = entry["length"]
                if length > MAX_PSARC_EXTRACT_FILE_BYTES:
                    raise ValueError(f"PSARC file exceeds the 512 MiB per-file extraction limit: {row['path']}")
                total += length
                if total > MAX_PSARC_EXTRACT_TOTAL_BYTES:
                    raise ValueError("PSARC expanded data exceeds the 8 GiB extraction limit")
                data = _read_psarc_entry(
                    stream, entry, block_sizes, block_size, archive_size,
                    compression, MAX_PSARC_EXTRACT_FILE_BYTES,
                )
                info = zipfile.ZipInfo(row["path"])
                info.compress_type = zipfile.ZIP_STORED
                output.writestr(info, data)
                extracted.append({
                    "file_id": file_id,
                    "path": row["path"],
                    "size": length,
                })
            metadata = {
                "format": "XP-PS3-Arabic-Studio PSARC extraction manifest",
                "source_format": report["format"],
                "source_version": report["version"],
                "source_compression": report["compression"],
                "source_flags": flags,
                "entry_order_preserved": True,
                "files": extracted,
                "limitations": [
                    "Extraction only; source PSARC is never modified.",
                    "Only validated zlib/raw blocks are supported.",
                    "LZMA, encrypted archives, and unverified PSARC variants are rejected.",
                    "Repacking is not implemented.",
                ],
            }
            output.writestr(
                "xp-psarc-extraction-manifest.json",
                json.dumps(metadata, ensure_ascii=False, indent=2).encode("utf-8"),
            )
    return {
        "format": "ZIP",
        "source_format": "PSARC",
        "entry_count": len(extracted),
        "uncompressed_bytes": total,
        "entry_order_preserved": True,
        "manifest_file": "xp-psarc-extraction-manifest.json",
        "files": extracted[:5000],
        "files_truncated": len(extracted) > 5000,
        "destination_bytes": destination.stat().st_size,
        "read_only_source": True,
        "repack_supported": False,
    }
