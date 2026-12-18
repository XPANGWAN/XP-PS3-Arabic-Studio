from __future__ import annotations

import json
import zipfile
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.background import BackgroundTask

app = FastAPI(title="XP PS3 Arabic Studio Processor", version="0.1.0")

# Browser access is configurable for deployments; set XP_ALLOWED_ORIGINS to a
# comma-separated allowlist in production. The wildcard default eases local testing.
_ALLOWED_ORIGINS = [origin.strip() for origin in os.getenv("XP_ALLOWED_ORIGINS", "*").split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(200 * 1024**3)))
MAX_FILES_IN_REPORT = int(os.getenv("MAX_FILES_IN_REPORT", "500"))
MAX_ASSET_SAMPLES = int(os.getenv("MAX_ASSET_SAMPLES", "30"))
MAX_TEXT_RESOURCE_BYTES = int(os.getenv("MAX_TEXT_RESOURCE_BYTES", str(5 * 1024 * 1024)))
MAX_XML_TEXT_ENTRIES = int(os.getenv("MAX_XML_TEXT_ENTRIES", "20000"))
MAX_JSON_TEXT_ENTRIES = int(os.getenv("MAX_JSON_TEXT_ENTRIES", "20000"))
EXTRACT_TIMEOUT_SECONDS = int(os.getenv("EXTRACT_TIMEOUT_SECONDS", "7200"))
EXTRACT_BIN = os.getenv("EXTRACTPS3ISO_BIN", "extractps3iso")
WORK_ROOT = Path(os.getenv("XP_WORK_ROOT", tempfile.gettempdir())) / "xp-ps3-arabic-studio"



ISO_SECTOR_SIZE = 2048
ISO_DESCRIPTOR_START_SECTOR = 16
ISO_DESCRIPTOR_MAX_SECTORS = 64
UDF_VRS_MAX_SECTORS = 32
UDF_ANCHOR_SECTOR = 256


def inspect_disc_descriptors(prefix: bytes) -> dict[str, Any]:
    """Read-only signature probe for ISO 9660 and UDF structures.

    This is a diagnostic only: it does not mount/traverse the filesystem,
    prove UDF revision compatibility, inspect PS3 encryption regions, or
    establish that file payloads can be extracted.
    """
    if not isinstance(prefix, bytes):
        raise ValueError("Disc prefix must be bytes")
    if len(prefix) < (ISO_DESCRIPTOR_START_SECTOR + 1) * ISO_SECTOR_SIZE:
        raise ValueError("Disc image is too small to contain a volume descriptor")

    iso_descriptors: list[dict[str, Any]] = []
    for sector_number in range(ISO_DESCRIPTOR_START_SECTOR, ISO_DESCRIPTOR_MAX_SECTORS):
        start = sector_number * ISO_SECTOR_SIZE
        end = start + ISO_SECTOR_SIZE
        if end > len(prefix):
            break
        sector = prefix[start:end]
        if sector[1:6] == b"CD001" and sector[6] == 1:
            iso_descriptors.append({
                "sector": sector_number,
                "type": sector[0],
            })
            if sector[0] == 255:
                break

    udf_identifiers: list[dict[str, Any]] = []
    for sector_number in range(ISO_DESCRIPTOR_START_SECTOR, UDF_VRS_MAX_SECTORS):
        start = sector_number * ISO_SECTOR_SIZE
        end = start + ISO_SECTOR_SIZE
        if end > len(prefix):
            break
        sector = prefix[start:end]
        identifier = sector[1:6]
        if identifier in (b"BEA01", b"NSR02", b"NSR03", b"TEA01"):
            udf_identifiers.append({
                "sector": sector_number,
                "identifier": identifier.decode("ascii"),
            })

    anchor_offset = UDF_ANCHOR_SECTOR * ISO_SECTOR_SIZE
    anchor_present = len(prefix) >= anchor_offset + ISO_SECTOR_SIZE
    anchor_tag_valid = False
    if anchor_present:
        anchor = prefix[anchor_offset:anchor_offset + ISO_SECTOR_SIZE]
        tag_id = int.from_bytes(anchor[0:2], "little")
        checksum = sum(anchor[index] for index in range(16) if index != 4) & 0xFF
        anchor_tag_valid = tag_id == 2 and anchor[4] == checksum

    return {
        "sector_size": ISO_SECTOR_SIZE,
        "iso9660": {
            "descriptor_count": len(iso_descriptors),
            "descriptors": iso_descriptors,
            "present": bool(iso_descriptors),
        },
        "udf": {
            "recognition_identifiers": udf_identifiers,
            "recognition_sequence_present": any(
                item["identifier"] in ("NSR02", "NSR03") for item in udf_identifiers
            ),
            "anchor_sector_256_present": anchor_present,
            "anchor_tag_valid": anchor_tag_valid,
        },
        "limitations": [
            "Signature probe only; no directory traversal or UDF revision/profile validation.",
            "Does not inspect PS3 sector encryption regions or decrypt file payloads.",
            "Does not validate multi-extent ISO 9660 files or prove extraction compatibility.",
        ],
    }


MAX_IRD_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_IRD_INFLATED_BYTES = 64 * 1024 * 1024
MAX_IRD_FILE_RECORDS = 200_000
MAX_JB_VERIFY_RESULT_ROWS = 5_000
MAX_JB_ZIP_UPLOAD_BYTES = 8 * 1024 * 1024 * 1024
MAX_JB_ZIP_ENTRIES = 200_000
MAX_JB_ZIP_UNCOMPRESSED_BYTES = 60 * 1024 * 1024 * 1024


MAX_PSARC_UPLOAD_BYTES = 8 * 1024 * 1024 * 1024
MAX_PSARC_ENTRIES = 200_000
MAX_PSARC_BLOCK_SIZE = 16 * 1024 * 1024
MAX_PSARC_MANIFEST_BYTES = 32 * 1024 * 1024
MAX_PSARC_REPORT_ROWS = 5_000


def _read_psarc_entry(stream: Any, entry: dict[str, Any], block_sizes: list[int], block_size: int, archive_size: int, compression: str, max_output: int) -> bytes:
    import zlib

    length = entry["length"]
    if length > max_output:
        raise ValueError("PSARC entry exceeds the configured inspection limit")
    chunk_count = (length + block_size - 1) // block_size if length else 0
    first = entry["block_index"]
    if first + chunk_count > len(block_sizes):
        raise ValueError("PSARC entry references blocks outside the block-size table")
    output = bytearray()
    offset = entry["offset"]
    for block_index in range(first, first + chunk_count):
        stored_size = block_sizes[block_index]
        expected_size = min(block_size, length - len(output))
        read_size = stored_size or expected_size
        if read_size <= 0 or offset < 0 or offset + read_size > archive_size:
            raise ValueError("PSARC entry block points outside the archive")
        stream.seek(offset)
        payload = stream.read(read_size)
        if len(payload) != read_size:
            raise ValueError("PSARC data block is truncated")
        if stored_size:
            if compression != "zlib":
                raise ValueError("This PSARC compression method is not supported by the read-only inspector")
            try:
                decoder = zlib.decompressobj()
                decoded = decoder.decompress(payload, expected_size + 1)
                if len(decoded) > expected_size or decoder.unconsumed_tail:
                    raise ValueError("PSARC compressed block exceeds its expected size")
                decoded += decoder.flush()
            except zlib.error as exc:
                raise ValueError("PSARC zlib block is invalid") from exc
            if not decoder.eof or decoder.unused_data or len(decoded) != expected_size:
                raise ValueError("PSARC compressed block has an invalid decoded size")
        else:
            decoded = payload
        output.extend(decoded)
        offset += read_size
        if len(output) > max_output:
            raise ValueError("PSARC entry exceeds the configured inspection limit")
    if len(output) != length:
        raise ValueError("PSARC entry decoded to an unexpected size")
    return bytes(output)


def inspect_psarc_archive(path: Path) -> dict[str, Any]:
    """Read-only PSARC v1.4-style TOC and manifest inspection; no extraction or writes."""
    import hashlib
    import struct

    archive_size = path.stat().st_size
    if archive_size < 32:
        raise ValueError("PSARC archive is shorter than its 32-byte header")
    with path.open("rb") as stream:
        header = stream.read(32)
        if header[:4] != b"PSAR":
            raise ValueError("PSARC archive has an invalid PSAR signature")
        version = int.from_bytes(header[4:8], "big")
        compression_raw = header[8:12]
        compression = compression_raw.decode("ascii", "replace")
        toc_length, entry_size, entry_count, block_size, flags = struct.unpack(">IIIII", header[12:32])
        if version != 0x00010004:
            raise ValueError("Only PSARC version 1.4 is currently supported by this inspector")
        if compression not in {"zlib", "lzma"}:
            raise ValueError("PSARC compression identifier is not recognized")
        if entry_size != 30:
            raise ValueError("PSARC TOC entry size is not the supported 30-byte layout")
        if entry_count < 1 or entry_count > MAX_PSARC_ENTRIES:
            raise ValueError("PSARC entry count is outside the supported limit")
        if block_size < 1 or block_size > MAX_PSARC_BLOCK_SIZE:
            raise ValueError("PSARC block size is outside the supported limit")
        table_bytes = entry_count * entry_size
        if toc_length < 32 + table_bytes or toc_length > archive_size or toc_length > 256 * 1024 * 1024:
            raise ValueError("PSARC TOC length is invalid or truncated")
        block_table_bytes = toc_length - 32 - table_bytes
        if block_table_bytes % 2:
            raise ValueError("PSARC block-size table has an invalid byte length")
        toc = stream.read(toc_length - 32)
        if len(toc) != toc_length - 32:
            raise ValueError("PSARC TOC is truncated")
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
        block_data = toc[table_bytes:]
        block_sizes = [
            int.from_bytes(block_data[index:index + 2], "big")
            for index in range(0, len(block_data), 2)
        ]
        for entry in entries:
            chunks = (entry["length"] + block_size - 1) // block_size if entry["length"] else 0
            if entry["block_index"] + chunks > len(block_sizes):
                raise ValueError("PSARC TOC entry references a missing block-size record")
            if entry["offset"] < toc_length or entry["offset"] > archive_size:
                raise ValueError("PSARC TOC entry data offset is outside the data region")
            stored_total = 0
            remaining = entry["length"]
            for block_size_record in block_sizes[entry["block_index"]:entry["block_index"] + chunks]:
                expected_chunk = min(block_size, remaining)
                stored_total += block_size_record or expected_chunk
                remaining -= expected_chunk
            if entry["offset"] + stored_total > archive_size:
                raise ValueError("PSARC entry block data is truncated or outside the archive")

        if flags & 0x04:
            raise ValueError("Encrypted PSARC archives are not supported by this inspector")
        if flags & ~0x07:
            raise ValueError("PSARC archive uses unknown flag bits")
        if compression != "zlib":
            raise ValueError("LZMA PSARC inspection is not enabled yet; zlib only is supported")

        manifest = _read_psarc_entry(
            stream, entries[0], block_sizes, block_size, archive_size,
            compression, MAX_PSARC_MANIFEST_BYTES,
        )
        try:
            manifest_text = manifest.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("PSARC manifest is not valid UTF-8") from exc
        names = manifest_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        while names and names[-1] == "":
            names.pop()
        if len(names) != entry_count - 1:
            raise ValueError("PSARC manifest entry count does not match the TOC")
        rows = []
        seen = set()
        total_uncompressed = 0
        for entry, name in zip(entries[1:], names):
            manifest_path = name.replace("\\", "/")
            if hashlib.md5(manifest_path.encode("utf-8"), usedforsecurity=False).digest() != entry["name_digest"]:
                raise ValueError("PSARC path digest does not match its TOC entry")
            normalized = manifest_path.lstrip("/") if flags & 0x02 else manifest_path
            parts = normalized.split("/")
            if not normalized or normalized.startswith("/") or any(part in {"", ".", ".."} for part in parts):
                raise ValueError("PSARC manifest contains an unsafe or empty path")
            if ":" in parts[0] or "\x00" in normalized:
                raise ValueError("PSARC manifest contains an unsafe path")
            key = normalized.casefold() if flags & 0x01 else normalized
            if key in seen:
                raise ValueError("PSARC manifest contains duplicate paths")
            seen.add(key)
            total_uncompressed += entry["length"]
            rows.append({
                "file_id": entry["index"] - 1,
                "path": normalized,
                "size": entry["length"],
                "compressed_blocks": sum(
                    1 for size in block_sizes[
                        entry["block_index"]:entry["block_index"] + (
                            (entry["length"] + block_size - 1) // block_size if entry["length"] else 0
                        )
                    ] if size
                ),
            })
        return {
            "format": "PSARC",
            "version": f"{version >> 16}.{version & 0xFFFF}",
            "compression": compression,
            "archive_flags": flags,
            "case_insensitive_paths": bool(flags & 0x01),
            "absolute_paths": bool(flags & 0x02),
            "encrypted": False,
            "block_size": block_size,
            "entry_count": entry_count - 1,
            "manifest_bytes": len(manifest),
            "uncompressed_bytes": total_uncompressed,
            "files": rows[:MAX_PSARC_REPORT_ROWS],
            "files_truncated": len(rows) > MAX_PSARC_REPORT_ROWS,
            "read_only": True,
            "limitations": [
                "Reads the PSARC v1.4 30-byte TOC layout and UTF-8 manifest only.",
                "Only zlib-compressed and uncompressed blocks are supported; LZMA and encrypted archives are rejected.",
                "No file payloads are extracted, changed, or repacked.",
                "A readable manifest does not guarantee every archive payload is valid.",
            ],
        }


@app.post("/api/v1/inspect-psarc")
async def inspect_psarc(file: UploadFile = File(...)) -> dict[str, Any]:
    """Inspect a PSARC archive's TOC and manifest without extracting files."""
    if not file.filename or Path(file.filename).suffix.lower() != ".psarc":
        raise HTTPException(status_code=400, detail="Choose a .psarc file.")
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    job_dir = Path(tempfile.mkdtemp(prefix="psarc-inspect-", dir=WORK_ROOT))
    archive_path = job_dir / "archive.psarc"
    try:
        size = 0
        with archive_path.open("wb") as target:
            while chunk := await file.read(8 * 1024 * 1024):
                size += len(chunk)
                if size > MAX_PSARC_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="PSARC archive exceeds the 8 GiB upload limit.")
                target.write(chunk)
        try:
            result = inspect_psarc_archive(archive_path)
        except (ValueError, OSError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        result["source"] = {"filename": Path(file.filename).name, "bytes_read": size}
        return result
    finally:
        await file.close()
        shutil.rmtree(job_dir, ignore_errors=True)


@app.post("/api/v1/extract-psarc")
async def extract_psarc(file: UploadFile = File(...)) -> FileResponse:
    """Extract a supported PSARC archive into a downloadable ZIP without changing the source."""
    if not file.filename or Path(file.filename).suffix.lower() != ".psarc":
        raise HTTPException(status_code=400, detail="Choose a .psarc file.")
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    job_dir = Path(tempfile.mkdtemp(prefix="psarc-extract-", dir=WORK_ROOT))
    archive_path = job_dir / "source.psarc"
    output_path = job_dir / "extracted.zip"
    try:
        size = 0
        with archive_path.open("wb") as target:
            while chunk := await file.read(8 * 1024 * 1024):
                size += len(chunk)
                if size > MAX_PSARC_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="PSARC archive exceeds the 8 GiB upload limit.")
                target.write(chunk)
        try:
            from psarc_extract import extract_psarc_to_zip
            result = extract_psarc_to_zip(archive_path, output_path)
        except (ValueError, OSError, zipfile.BadZipFile) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        download_name = Path(file.filename).stem + ".extracted.zip"
        return FileResponse(
            path=output_path,
            media_type="application/zip",
            filename=download_name,
            headers={
                "X-XP-PSARC-Entries": str(result["entry_count"]),
                "X-XP-PSARC-Order-Preserved": "true",
                "X-XP-PSARC-Repack-Supported": "false",
            },
            background=BackgroundTask(shutil.rmtree, job_dir, ignore_errors=True),
        )
    except Exception:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise
    finally:
        await file.close()


@app.post("/api/v1/scan-psarc-zip")
async def scan_psarc_zip(file: UploadFile = File(...)) -> dict[str, Any]:
    """Inventory a ZIP exported by the PSARC extractor and parse supported UTF-8 text resources."""
    if not file.filename or Path(file.filename).suffix.lower() != ".zip":
        raise HTTPException(status_code=400, detail="Choose an extracted .zip file.")
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    job_dir = Path(tempfile.mkdtemp(prefix="psarc-scan-", dir=WORK_ROOT))
    zip_path = job_dir / "resources.zip"
    try:
        size = 0
        with zip_path.open("wb") as target:
            while chunk := await file.read(8 * 1024 * 1024):
                size += len(chunk)
                if size > MAX_PSARC_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="ZIP upload exceeds the 8 GiB limit.")
                target.write(chunk)
        try:
            from resource_scan import scan_extracted_zip
            result = scan_extracted_zip(zip_path)
        except (ValueError, OSError, zipfile.BadZipFile) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        result["source"] = {"filename": Path(file.filename).name, "bytes_read": size}
        return result
    finally:
        await file.close()
        shutil.rmtree(job_dir, ignore_errors=True)


class _IrdReader:
    def __init__(self, data: bytes):
        self.data = data
        self.offset = 0

    def read(self, size: int) -> bytes:
        if size < 0 or self.offset + size > len(self.data):
            raise ValueError("IRD file is truncated")
        value = self.data[self.offset:self.offset + size]
        self.offset += size
        return value

    def read_u8(self) -> int:
        return self.read(1)[0]

    def read_u32(self) -> int:
        return int.from_bytes(self.read(4), "little")

    def read_u64(self) -> int:
        return int.from_bytes(self.read(8), "little")


def _inflate_ird_blob(data: bytes, label: str) -> bytes:
    import zlib
    if not data:
        return b""
    if data[:2] != b"\x1f\x8b":
        if len(data) > MAX_IRD_INFLATED_BYTES:
            raise ValueError(f"IRD {label} exceeds the size limit")
        return data
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        output = decoder.decompress(data, MAX_IRD_INFLATED_BYTES + 1)
        if len(output) > MAX_IRD_INFLATED_BYTES or decoder.unconsumed_tail:
            raise ValueError(f"IRD {label} exceeds the decompressed size limit")
        output += decoder.flush()
    except zlib.error as exc:
        raise ValueError(f"IRD {label} gzip stream is invalid") from exc
    if len(output) > MAX_IRD_INFLATED_BYTES or not decoder.eof or decoder.unused_data:
        raise ValueError(f"IRD {label} gzip stream is incomplete or too large")
    return output


def _parse_ird_iso_header(header_blob: bytes) -> list[dict[str, Any]]:
    """Read the embedded ISO9660/Joliet header used to map sector keys to paths."""
    import struct

    data = _inflate_ird_blob(header_blob, "embedded ISO header")
    block = 2048
    descriptor = None
    encoding = "ascii"
    for sector_index in range(16, min(80, len(data) // block)):
        sector = data[sector_index * block:(sector_index + 1) * block]
        if len(sector) != block or sector[1:6] != b"CD001":
            break
        if sector[0] == 2:
            descriptor, encoding = sector, "utf-16-be"
            break
        if sector[0] == 1 and descriptor is None:
            descriptor, encoding = sector, "ascii"
        if sector[0] == 255:
            break
    if descriptor is None:
        raise ValueError("IRD embedded header has no ISO9660 volume descriptor")

    root = descriptor[156:190]
    if len(root) < 34 or root[0] < 34:
        raise ValueError("IRD embedded ISO root directory record is invalid")
    root_extent = struct.unpack_from("<I", root, 2)[0]
    root_size = struct.unpack_from("<I", root, 10)[0]
    files: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    visited: set[tuple[int, int]] = set()

    def read_directory(extent: int, size: int, parent: str, depth: int) -> None:
        if depth > 64:
            raise ValueError("IRD embedded ISO directory nesting is too deep")
        key = (extent, size)
        if key in visited:
            return
        visited.add(key)
        start = extent * block
        if start > len(data) or size > len(data) - start:
            raise ValueError("IRD embedded ISO directory is outside the header data")
        directory = data[start:start + size]
        pos = 0
        while pos < len(directory):
            length = directory[pos]
            if length == 0:
                pos = ((pos // block) + 1) * block
                continue
            record = directory[pos:pos + length]
            if len(record) != length or length < 34 or record[32] > length - 33:
                raise ValueError("IRD embedded ISO directory record is malformed")
            name_bytes = record[33:33 + record[32]]
            if encoding == "utf-16-be":
                name = name_bytes.decode("utf-16-be", "replace")
            else:
                name = name_bytes.decode("ascii", "replace")
            name = name.split(";", 1)[0].rstrip("\x00")
            flags = record[25]
            child_extent = struct.unpack_from("<I", record, 2)[0]
            child_size = struct.unpack_from("<I", record, 10)[0]
            if not (flags & 0x02 and name in ("", ".", "..")) and name not in ("", ".", ".."):
                path = f"{parent}/{name}" if parent else name
                if flags & 0x02:
                    read_directory(child_extent, child_size, path, depth + 1)
                else:
                    if path not in files:
                        files[path] = {
                            "name": path,
                            "first_extent": child_extent,
                            "extents": [(child_extent, child_size)],
                            "size": child_size,
                        }
                        order.append(path)
                    else:
                        files[path]["extents"].append((child_extent, child_size))
                        files[path]["size"] += child_size
            pos += length

    read_directory(root_extent, root_size, "", 0)
    return [files[name] for name in order]


def inspect_ird_metadata(data: bytes, include_records: bool = False) -> dict[str, Any]:
    """Parse IRD v6-v9, validate its CRC32, and optionally resolve ISO file paths."""
    import zlib

    if not data or len(data) > MAX_IRD_UPLOAD_BYTES:
        raise ValueError("IRD file is empty or exceeds the 2 MiB upload limit")
    payload = _inflate_ird_blob(data, "container")
    reader = _IrdReader(payload)
    if reader.read(4) != b"3IRD":
        raise ValueError("IRD magic signature is invalid")
    version = reader.read_u8()
    if version < 6 or version > 9:
        raise ValueError("Unsupported IRD version; supported versions are 6-9")
    try:
        title_id = reader.read(9).decode("ascii")
        title_length = reader.read_u8()
        title = reader.read(title_length).decode("utf-8")
        system_version = reader.read(4).decode("ascii")
        game_version = reader.read(5).decode("ascii")
        app_version = reader.read(5).decode("ascii")
    except UnicodeDecodeError as exc:
        raise ValueError("IRD contains invalid text metadata") from exc
    if not title_id.strip() or any(ch not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" for ch in title_id):
        raise ValueError("IRD title ID is malformed")

    version_id = reader.read_u32() if version == 7 else None
    header_length = reader.read_u32()
    if header_length > MAX_IRD_INFLATED_BYTES:
        raise ValueError("IRD embedded header exceeds the size limit")
    header_blob = reader.read(header_length)
    footer_length = reader.read_u32()
    if footer_length > MAX_IRD_INFLATED_BYTES:
        raise ValueError("IRD embedded footer exceeds the size limit")
    reader.read(footer_length)

    region_count = reader.read_u8()
    if region_count > 64:
        raise ValueError("IRD region count is unreasonable")
    for _ in range(region_count):
        reader.read(16)

    file_count = reader.read_u32()
    if file_count > MAX_IRD_FILE_RECORDS:
        raise ValueError("IRD file count exceeds the processing limit")
    file_records = []
    previous_offset = -1
    for _ in range(file_count):
        sector_offset = reader.read_u64()
        file_hash = reader.read(16)
        if sector_offset < previous_offset:
            raise ValueError("IRD file sector offsets are not ordered")
        previous_offset = sector_offset
        file_records.append((sector_offset, file_hash))

    reader.read_u32()
    if version == 9:
        reader.read(115)
    reader.read(32)
    if version < 9:
        reader.read(115)
    reader.read_u32()
    if reader.offset + 4 != len(payload):
        raise ValueError("IRD has an invalid length or unexpected trailing data")
    stored_crc = reader.read_u32()
    calculated_crc = zlib.crc32(payload[:-4]) & 0xFFFFFFFF
    if stored_crc != calculated_crc:
        raise ValueError("IRD CRC32 checksum does not match")

    result = {
        "format": "3IRD",
        "version": version,
        "title_id": title_id,
        "title": title,
        "system_version": system_version,
        "game_version": game_version,
        "app_version": app_version,
        "version_id": version_id,
        "region_hash_count": region_count,
        "file_hash_count": file_count,
        "crc32_valid": True,
        "structure_valid": True,
        "metadata_only": True,
        "limitations": [
            "File-level MD5 comparison is not performed by this metadata endpoint.",
            "The embedded ISO header is parsed only when the validator requests path mapping.",
            "Encrypted ISO sectors are not decrypted.",
        ],
    }
    if include_records:
        result["_file_records"] = file_records
        result["_iso_files"] = _parse_ird_iso_header(header_blob)
    return result


def _normalize_ird_path(path: str) -> str:
    normalized = path.replace("\\", "/").strip("/").lower()
    parts = []
    for part in normalized.split("/"):
        if part.endswith("."):
            part = part.rstrip(".")
        elif part.endswith("_"):
            part = part[:-1]
        parts.append(part)
    return "/".join(part for part in parts if part)


def _zip_member_path(name: str) -> str | None:
    import re
    import stat
    from pathlib import PurePosixPath

    if "\\" in name or "\x00" in name:
        raise ValueError("ZIP contains an unsafe path")
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError("ZIP contains an unsafe path")
    if re.match(r"^[A-Za-z]:", name):
        raise ValueError("ZIP contains a drive-qualified path")
    return str(path)


def verify_ird_against_jb_zip(ird_data: bytes, zip_path: Path) -> dict[str, Any]:
    import hashlib
    import zipfile

    ird = inspect_ird_metadata(ird_data, include_records=True)
    expected_records = ird.pop("_file_records")
    iso_files = ird.pop("_iso_files")
    offset_to_file = {entry["first_extent"]: entry for entry in iso_files}
    if not iso_files:
        raise ValueError("IRD embedded ISO header could not provide file paths")
    if len(expected_records) > MAX_IRD_FILE_RECORDS:
        raise ValueError("IRD file count exceeds the verification limit")

    expected_paths: dict[str, tuple[int, bytes]] = {}
    for offset, digest in expected_records:
        iso_entry = offset_to_file.get(offset)
        if iso_entry is None:
            raise ValueError(f"IRD sector offset {offset} has no matching embedded ISO file entry")
        key = _normalize_ird_path(iso_entry["name"])
        if key in expected_paths:
            raise ValueError("IRD maps multiple sector records to the same normalized path")
        expected_paths[key] = (offset, digest, iso_entry["name"])

    with zipfile.ZipFile(zip_path, "r") as archive:
        infos = archive.infolist()
        if len(infos) > MAX_JB_ZIP_ENTRIES:
            raise ValueError("ZIP contains too many entries")
        total_uncompressed = 0
        member_map: dict[str, zipfile.ZipInfo] = {}
        all_paths = []
        for info in infos:
            if info.is_dir():
                continue
            member = _zip_member_path(info.filename)
            if member is None:
                continue
            mode = (info.external_attr >> 16) & 0xFFFF
            if (mode & 0o170000) == 0o120000:
                raise ValueError("ZIP symbolic links are not accepted")
            if info.file_size < 0 or info.file_size > MAX_JB_ZIP_UNCOMPRESSED_BYTES:
                raise ValueError("ZIP member exceeds the uncompressed size limit")
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_JB_ZIP_UNCOMPRESSED_BYTES:
                raise ValueError("ZIP exceeds the total uncompressed size limit")
            key = _normalize_ird_path(member)
            if key in member_map:
                raise ValueError("ZIP contains duplicate paths after normalization")
            member_map[key] = info
            all_paths.append(key)

        # Accept either the disc root or a single enclosing folder containing it.
        first_components = {path.split("/", 1)[0] for path in all_paths if "/" in path}
        if len(first_components) == 1:
            wrapper = next(iter(first_components))
            if any(path.startswith(wrapper + "/ps3_game/") or path.startswith(wrapper + "/ps3_update/") for path in all_paths):
                prefix = wrapper + "/"
                remapped = {}
                for key, info in member_map.items():
                    mapped_key = key[len(prefix):] if key.startswith(prefix) else key
                    if mapped_key in remapped:
                        raise ValueError("ZIP contains duplicate paths after wrapper normalization")
                    remapped[mapped_key] = info
                member_map = remapped

        ok_count = invalid_count = missing_count = 0
        results = []
        actual_bytes_hashed = 0
        for key, (offset, expected_md5, display_path) in expected_paths.items():
            info = member_map.get(key)
            if info is None:
                missing_count += 1
                if len(results) < MAX_JB_VERIFY_RESULT_ROWS:
                    results.append({"path": display_path, "sector": offset, "status": "missing"})
                continue
            digest = hashlib.md5(usedforsecurity=False)
            actual_size = 0
            with archive.open(info, "r") as stream:
                while True:
                    chunk = stream.read(4 * 1024 * 1024)
                    if not chunk:
                        break
                    actual_size += len(chunk)
                    actual_bytes_hashed += len(chunk)
                    if actual_bytes_hashed > MAX_JB_ZIP_UNCOMPRESSED_BYTES:
                        raise ValueError("Total bytes hashed exceed the verification limit")
                    if actual_size > info.file_size:
                        raise ValueError("ZIP member expanded beyond its declared size")
                    digest.update(chunk)
            actual_md5 = digest.digest()
            if actual_size != info.file_size or actual_md5 != expected_md5:
                invalid_count += 1
                status = "invalid"
            else:
                ok_count += 1
                status = "ok"
            if len(results) < MAX_JB_VERIFY_RESULT_ROWS:
                results.append({
                    "path": display_path,
                    "sector": offset,
                    "size": actual_size,
                    "md5": digest.hexdigest(),
                    "status": status,
                })

        expected_keys = set(expected_paths)
        extras = sorted(path for path in member_map if path not in expected_keys)
        return {
            "title_id": ird["title_id"],
            "title": ird["title"],
            "ird_version": ird["version"],
            "crc32_valid": ird["crc32_valid"],
            "checked_files": len(expected_paths),
            "ok": ok_count,
            "invalid": invalid_count,
            "missing": missing_count,
            "extra_files": extras[:500],
            "extra_file_count": len(extras),
            "results": results[:5000],
            "results_truncated": len(expected_paths) > MAX_JB_VERIFY_RESULT_ROWS,
            "limitations": [
                "Validation compares file payload MD5 values using paths resolved from the IRD embedded ISO header.",
                "This ZIP workflow validates JB-folder files only; it does not validate encrypted ISO sectors or region hashes.",
                "Special cases such as generated LIC.DAT replacements are reported as invalid unless their bytes match the IRD exactly.",
            ],
        }



def parse_param_sfo(path: Path) -> dict[str, Any]:
    """Read common PARAM.SFO string and integer values without modifying the file."""
    import struct

    data = path.read_bytes()
    if len(data) < 20 or data[:4] != b"\x00PSF":
        raise ValueError("PARAM.SFO has an invalid header")

    _, _version, key_offset, data_offset, count = struct.unpack_from("<4sIIII", data, 0)
    if count > 10000 or 20 + count * 16 > len(data):
        raise ValueError("PARAM.SFO entry table is invalid")

    result: dict[str, Any] = {}
    for index in range(count):
        entry = 20 + index * 16
        key_rel, fmt, length, max_length, value_rel = struct.unpack_from("<HHIII", data, entry)
        key_pos = key_offset + key_rel
        value_pos = data_offset + value_rel
        if key_pos >= len(data) or value_pos + length > len(data) or length > max_length:
            continue
        key_end = data.find(b"\x00", key_pos, min(len(data), key_pos + 256))
        if key_end < 0:
            continue
        key = data[key_pos:key_end].decode("utf-8", "replace")
        raw = data[value_pos:value_pos + length]
        if fmt in (0x0204, 0x0004):
            value: Any = raw.split(b"\x00", 1)[0].decode("utf-8", "replace")
        elif fmt == 0x0404 and length >= 4:
            value = struct.unpack_from("<I", raw)[0]
        else:
            continue
        result[key] = value
    return result



# Broad, game-agnostic file hints. These are discovery hints, not format decoders.
ASSET_EXTENSIONS = {
    "text_config": {".txt", ".xml", ".json", ".csv", ".ini", ".cfg", ".yaml", ".yml", ".lua", ".po", ".pot", ".strings"},
    "archives": {".arc", ".pak", ".psarc", ".pck", ".big", ".wad", ".bundle", ".zip"},
    "fonts": {".fnt", ".ttf", ".otf", ".otc"},
    "images": {".png", ".jpg", ".jpeg", ".dds", ".bmp", ".tga", ".webp", ".gim", ".gxt"},
    "audio": {".at3", ".wav", ".mp3", ".ogg", ".vag", ".adx", ".wem", ".xma"},
    "video": {".usm", ".m2v", ".mp4", ".bik", ".wmv", ".avi"},
    "ps3_binaries": {".self", ".sprx", ".elf", ".edat", ".sdat"},
}


def classify_asset(path: str) -> str:
    suffix = Path(path).suffix.lower()
    for category, extensions in ASSET_EXTENSIONS.items():
        if suffix in extensions:
            return category
    return "other"


def new_asset_inventory() -> dict[str, Any]:
    categories = (*ASSET_EXTENSIONS.keys(), "other")
    return {
        "category_counts": {category: 0 for category in categories},
        "sample_paths": {category: [] for category in categories},
        "extension_counts": {},
        "scanned_file_count": 0,
    }


def add_asset_to_inventory(inventory: dict[str, Any], path: str) -> None:
    category = classify_asset(path)
    inventory["category_counts"][category] += 1
    samples = inventory["sample_paths"][category]
    if len(samples) < MAX_ASSET_SAMPLES:
        samples.append(path)
    suffix = Path(path).suffix.lower() or "[no extension]"
    extensions = inventory["extension_counts"]
    extensions[suffix] = extensions.get(suffix, 0) + 1
    inventory["scanned_file_count"] += 1


def finish_asset_inventory(inventory: dict[str, Any]) -> dict[str, Any]:
    inventory["extension_counts"] = dict(sorted(inventory["extension_counts"].items()))
    inventory["note"] = "Categories are extension-based discovery hints only; contents are not decoded or translated."
    return inventory


def discover_assets(files: list[dict[str, Any]]) -> dict[str, Any]:
    inventory = new_asset_inventory()
    for entry in files:
        add_asset_to_inventory(inventory, entry["path"])
    return finish_asset_inventory(inventory)



def decode_xml_resource(data: bytes) -> dict[str, Any]:
    """Safely extract translatable XML text nodes; this does not rewrite game files."""
    if not data:
        raise ValueError("XML resource is empty")
    if len(data) > MAX_TEXT_RESOURCE_BYTES:
        raise ValueError("XML resource exceeds the configured size limit")
    probe = data.upper()
    if b"<!DOCTYPE" in probe or b"<!ENTITY" in probe:
        raise ValueError("XML declarations with DTD/entities are not accepted")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid XML resource: {exc}") from exc

    entries: list[dict[str, str]] = []

    def visit(element: ET.Element, parent_path: str, depth: int = 0) -> None:
        if depth > 256:
            raise ValueError("XML resource nesting is too deep")
        tag = str(element.tag)
        segment = tag.split("}", 1)[-1]
        path = f"{parent_path}/{segment}"
        if element.text and element.text.strip():
            entries.append({"path": path, "text": element.text})
        if len(entries) > MAX_XML_TEXT_ENTRIES:
            raise ValueError("XML resource contains too many text entries")
        for child in list(element):
            visit(child, path, depth + 1)
            if child.tail and child.tail.strip():
                entries.append({"path": path + "/#tail", "text": child.tail})
                if len(entries) > MAX_XML_TEXT_ENTRIES:
                    raise ValueError("XML resource contains too many text entries")

    visit(root, "")
    return {
        "format": "xml",
        "root": str(root.tag).split("}", 1)[-1],
        "entry_count": len(entries),
        "entries": entries,
        "note": "Text extraction only. Original XML is unchanged; game-specific references and binary resources are not inferred.",
    }


def decode_json_resource(data: bytes) -> dict[str, Any]:
    """Extract JSON string leaves with RFC 6901 pointers; never executes embedded content."""
    if not data:
        raise ValueError("JSON resource is empty")
    if len(data) > MAX_TEXT_RESOURCE_BYTES:
        raise ValueError("JSON resource exceeds the configured size limit")

    def reject_constant(value: str) -> None:
        raise ValueError(f"JSON resource contains invalid numeric constant: {value}")

    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"JSON resource contains duplicate object key: {key}")
            result[key] = value
        return result

    try:
        document = json.loads(
            data.decode("utf-8-sig"),
            parse_constant=reject_constant,
            object_pairs_hook=unique_object,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError(f"Invalid JSON resource: {exc}") from exc

    entries: list[dict[str, str]] = []

    def escape_pointer(segment: str) -> str:
        return segment.replace("~", "~0").replace("/", "~1")

    def visit(value: Any, pointer: str = "", depth: int = 0) -> None:
        if depth > 256:
            raise ValueError("JSON resource nesting is too deep")
        if isinstance(value, str):
            if value.strip():
                entries.append({"pointer": pointer, "text": value})
                if len(entries) > MAX_JSON_TEXT_ENTRIES:
                    raise ValueError("JSON resource contains too many text entries")
        elif isinstance(value, dict):
            for key, child in value.items():
                visit(child, pointer + "/" + escape_pointer(key), depth + 1)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, pointer + "/" + str(index), depth + 1)

    try:
        visit(document)
    except RecursionError as exc:
        raise ValueError("JSON resource nesting is too deep") from exc

    return {
        "format": "json",
        "entry_count": len(entries),
        "entries": entries,
        "note": "String extraction only. JSON structure and source file are unchanged; pointers use RFC 6901 escaping.",
    }


def apply_json_translations(data: bytes, translations: dict[str, str]) -> dict[str, Any]:
    """Apply pointer-keyed translations to existing JSON strings, preserving all other values."""
    inspected = decode_json_resource(data)
    try:
        document = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError(f"Invalid JSON resource: {exc}") from exc

    available = {entry["pointer"] for entry in inspected["entries"]}
    unknown = set(translations) - available
    if unknown:
        raise ValueError("Translation contains unknown or non-string JSON pointers: " + ", ".join(sorted(unknown)[:10]))

    def decode_pointer(pointer: str) -> list[str]:
        if pointer == "":
            return []
        if not pointer.startswith("/"):
            raise ValueError(f"Invalid JSON Pointer: {pointer}")
        tokens = []
        for token in pointer[1:].split("/"):
            index = 0
            while index < len(token):
                if token[index] == "~":
                    if index + 1 >= len(token) or token[index + 1] not in "01":
                        raise ValueError(f"Invalid JSON Pointer escape: {pointer}")
                    index += 2
                else:
                    index += 1
            tokens.append(token.replace("~1", "/").replace("~0", "~"))
        return tokens

    for pointer, translated in translations.items():
        if not isinstance(translated, str):
            raise ValueError(f"Translation for {pointer} must be a string")
        tokens = decode_pointer(pointer)
        target: Any = document
        for token in tokens[:-1]:
            if isinstance(target, list):
                if not token.isdigit() or (len(token) > 1 and token.startswith("0")):
                    raise ValueError(f"Invalid array index in JSON Pointer: {pointer}")
                index = int(token)
                if index >= len(target):
                    raise ValueError(f"JSON Pointer does not exist: {pointer}")
                target = target[index]
            elif isinstance(target, dict) and token in target:
                target = target[token]
            else:
                raise ValueError(f"JSON Pointer does not exist: {pointer}")

        if not tokens:
            if not isinstance(target, str):
                raise ValueError("The root JSON value is not a translatable string")
            document = translated
        else:
            final = tokens[-1]
            if isinstance(target, list):
                if not final.isdigit() or (len(final) > 1 and final.startswith("0")):
                    raise ValueError(f"Invalid array index in JSON Pointer: {pointer}")
                index = int(final)
                if index >= len(target) or not isinstance(target[index], str):
                    raise ValueError(f"JSON Pointer does not identify a string: {pointer}")
                target[index] = translated
            elif isinstance(target, dict) and final in target and isinstance(target[final], str):
                target[final] = translated
            else:
                raise ValueError(f"JSON Pointer does not identify a string: {pointer}")

    return {
        "format": "json",
        "translated_count": len(translations),
        "resource": document,
        "note": "JSON structure and non-translated values are preserved; output formatting is normalized.",
    }


@app.post("/api/v1/inspect-resource")
async def inspect_text_resource(file: UploadFile = File(...)) -> dict[str, Any]:
    """Inspect a standalone XML or JSON text resource without extracting archives."""
    suffix = Path(file.filename).suffix.lower() if file.filename else ""
    if suffix not in {".xml", ".json"}:
        raise HTTPException(status_code=400, detail="Only standalone .xml and .json resources are supported.")
    try:
        data = await file.read(MAX_TEXT_RESOURCE_BYTES + 1)
        try:
            decoded = decode_xml_resource(data) if suffix == ".xml" else decode_json_resource(data)
        except ValueError as exc:
            status = 413 if "size limit" in str(exc) else 422
            raise HTTPException(status_code=status, detail=str(exc)) from exc
        decoded["source"] = {"filename": Path(file.filename).name, "size": len(data)}
        return decoded
    finally:
        await file.close()


@app.post("/api/v1/apply-json-translations")
async def apply_json_resource_translations(
    file: UploadFile = File(...),
    translations: UploadFile = File(...),
) -> dict[str, Any]:
    """Apply a JSON object of RFC 6901 pointer -> translated string values."""
    try:
        if not file.filename or Path(file.filename).suffix.lower() != ".json":
            raise HTTPException(status_code=400, detail="The source resource must be a .json file.")
        if not translations.filename or Path(translations.filename).suffix.lower() != ".json":
            raise HTTPException(status_code=400, detail="The translations file must be a .json file.")

        source_data = await file.read(MAX_TEXT_RESOURCE_BYTES + 1)
        translations_data = await translations.read(MAX_TEXT_RESOURCE_BYTES + 1)
        if len(source_data) > MAX_TEXT_RESOURCE_BYTES or len(translations_data) > MAX_TEXT_RESOURCE_BYTES:
            raise HTTPException(status_code=413, detail="Source or translations file exceeds the configured size limit.")

        try:
            mapping = json.loads(translations_data.decode("utf-8-sig"))
            if not isinstance(mapping, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in mapping.items()):
                raise ValueError("Translations must be a JSON object containing string pointer keys and string values.")
            result = apply_json_translations(source_data, mapping)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        result["source"] = {
            "filename": Path(file.filename).name,
            "translations_filename": Path(translations.filename).name,
        }
        return result
    finally:
        await file.close()
        await translations.close()


def build_report(game_root: Path) -> dict[str, Any]:
    game_dir = game_root / "PS3_GAME"
    sfo = game_dir / "PARAM.SFO"
    if not game_dir.is_dir() or not sfo.is_file():
        raise ValueError("The extracted image does not contain PS3_GAME/PARAM.SFO")

    metadata = parse_param_sfo(sfo)
    files: list[dict[str, Any]] = []
    total_bytes = 0
    total_files = 0
    asset_inventory = new_asset_inventory()
    for item in game_dir.rglob("*"):
        if not item.is_file():
            continue
        try:
            size = item.stat().st_size
            relative = item.relative_to(game_root).as_posix()
        except OSError:
            continue
        total_bytes += size
        total_files += 1
        add_asset_to_inventory(asset_inventory, relative)
        if len(files) < MAX_FILES_IN_REPORT:
            files.append({"path": relative, "size": size})
    files.sort(key=lambda entry: entry["path"].lower())

    return {
        "status": "extracted",
        "disc_sfb_found": (game_root / "PS3_DISC.SFB").is_file(),
        "game_metadata": {
            key: metadata.get(key)
            for key in ("TITLE", "TITLE_ID", "CATEGORY", "APP_VER", "VERSION", "SYSTEM_VER", "PS3_SYSTEM_VER")
            if metadata.get(key) is not None
        },
        "file_count_total": total_files,
        "file_count_in_manifest": len(files),
        "file_count_truncated": total_files > len(files),
        "game_files_total_bytes": total_bytes,
        "files": files,
        "asset_discovery": finish_asset_inventory(asset_inventory),
        "next_step": "Inspect candidate resources with a format-specific decoder before editing or rebuilding them.",
    }


@app.post("/api/v1/probe-ps3-iso")
async def probe_ps3_iso(file: UploadFile = File(...)) -> dict[str, Any]:
    """Read only the ISO/UDF descriptor area; does not extract or modify the image."""
    if not file.filename or Path(file.filename).suffix.lower() != ".iso":
        raise HTTPException(status_code=400, detail="Choose a .iso file.")
    prefix_limit = (UDF_ANCHOR_SECTOR + 1) * ISO_SECTOR_SIZE
    try:
        prefix = await file.read(prefix_limit)
        try:
            result = inspect_disc_descriptors(prefix)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        result["source"] = {
            "filename": Path(file.filename).name,
            "bytes_read": len(prefix),
            "read_only": True,
        }
        return result
    finally:
        await file.close()


@app.post("/api/v1/inspect-ird")
async def inspect_ird(file: UploadFile = File(...)) -> dict[str, Any]:
    if not file.filename or Path(file.filename).suffix.lower() != ".ird":
        raise HTTPException(status_code=400, detail="Choose an .ird file.")
    try:
        data = await file.read(MAX_IRD_UPLOAD_BYTES + 1)
        try:
            result = inspect_ird_metadata(data)
        except (ValueError, UnicodeDecodeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        result["source"] = {"filename": Path(file.filename).name, "bytes_read": len(data)}
        return result
    finally:
        await file.close()


@app.post("/api/v1/verify-ird-jb-zip")
async def verify_ird_jb_zip(
    ird_file: UploadFile = File(...),
    game_zip: UploadFile = File(...),
) -> dict[str, Any]:
    """Compare a ZIP of a decrypted PS3 JB folder with IRD file hashes."""
    if not ird_file.filename or Path(ird_file.filename).suffix.lower() != ".ird":
        raise HTTPException(status_code=400, detail="Choose an .ird file.")
    if not game_zip.filename or Path(game_zip.filename).suffix.lower() != ".zip":
        raise HTTPException(status_code=400, detail="Choose a .zip containing the game folder.")

    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    job_dir = Path(tempfile.mkdtemp(prefix="ird-verify-", dir=WORK_ROOT))
    zip_path = job_dir / "game.zip"
    try:
        ird_data = await ird_file.read(MAX_IRD_UPLOAD_BYTES + 1)
        if len(ird_data) > MAX_IRD_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="IRD exceeds the 2 MiB limit.")
        size = 0
        with zip_path.open("wb") as target:
            while chunk := await game_zip.read(8 * 1024 * 1024):
                size += len(chunk)
                if size > MAX_JB_ZIP_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Game ZIP exceeds the 8 GiB upload limit.")
                target.write(chunk)
        try:
            result = verify_ird_against_jb_zip(ird_data, zip_path)
        except (ValueError, zipfile.BadZipFile, OSError, RuntimeError, EOFError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        result["source"] = {
            "ird_filename": Path(ird_file.filename).name,
            "zip_filename": Path(game_zip.filename).name,
            "zip_bytes": size,
            "mode": "decrypted-jb-folder",
        }
        return result
    finally:
        await ird_file.close()
        await game_zip.close()
        shutil.rmtree(job_dir, ignore_errors=True)


@app.get("/health")
def health() -> dict[str, str]:
    binary = shutil.which(EXTRACT_BIN)
    return {
        "status": "ok",
        "extractor": "available" if binary else "missing",
        "extractor_name": EXTRACT_BIN,
    }


@app.post("/api/v1/inspect-ps3-iso")
async def inspect_ps3_iso(file: UploadFile = File(...)) -> dict[str, Any]:
    if not file.filename or Path(file.filename).suffix.lower() != ".iso":
        raise HTTPException(status_code=400, detail="Choose a .iso file.")

    extractor = shutil.which(EXTRACT_BIN)
    if not extractor:
        raise HTTPException(status_code=503, detail="extractps3iso is not installed on this processor.")

    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    job_dir = Path(tempfile.mkdtemp(prefix="job-", dir=WORK_ROOT))
    iso_path = job_dir / "source.iso"
    output_dir = job_dir / "extracted"
    output_dir.mkdir()

    size = 0
    try:
        with iso_path.open("wb") as target:
            while chunk := await file.read(8 * 1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="ISO exceeds the configured upload limit.")
                target.write(chunk)

        if size == 0:
            raise HTTPException(status_code=400, detail="The selected ISO is empty.")

        try:
            completed = subprocess.run(
                [extractor, str(iso_path), str(output_dir)],
                capture_output=True,
                text=True,
                timeout=EXTRACT_TIMEOUT_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise HTTPException(status_code=408, detail="PS3 ISO extraction timed out.")

        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "Extractor failed")[-2000:]
            raise HTTPException(status_code=422, detail=f"Could not extract this image: {detail}")

        candidates = [output_dir, *[p.parent.parent for p in output_dir.rglob("PARAM.SFO")]]
        game_root = next(
            (p for p in candidates if (p / "PS3_GAME" / "PARAM.SFO").is_file()),
            None,
        )
        if game_root is None:
            raise HTTPException(
                status_code=422,
                detail="Extraction finished, but a valid PS3_GAME/PARAM.SFO layout was not found. The ISO may be encrypted, incomplete, or unsupported.",
            )

        report = build_report(game_root)
        report["source"] = {"filename": Path(file.filename).name, "size": size}
        report["temporary_job"] = True
        report["retention"] = "Temporary files are deleted after the response."
        return report
    finally:
        await file.close()
        shutil.rmtree(job_dir, ignore_errors=True)
