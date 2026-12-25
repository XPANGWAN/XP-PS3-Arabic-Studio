"""Bounded PSARC reader and deterministic zlib archive rebuilder.

Supports the common 1.4 / 30-byte TOC / 16-bit block-size layout.
Encrypted and LZMA variants are intentionally rejected.
"""
from __future__ import annotations

import hashlib
import io
import math
import struct
import zlib
from dataclasses import dataclass
from typing import BinaryIO


MAX_ARCHIVE_BYTES = 300 * 1024 * 1024
MAX_REBUILD_TOTAL_BYTES = 128 * 1024 * 1024
MAX_ENTRIES = 10_000
MAX_ENTRY_BYTES = 64 * 1024 * 1024
MAX_TOTAL_EXTRACTED_BYTES = 256 * 1024 * 1024
MAX_MANIFEST_BYTES = 4 * 1024 * 1024


class PsarcError(ValueError):
    pass


@dataclass(frozen=True)
class PsarcEntry:
    path: str
    digest: bytes
    first_block: int
    uncompressed_size: int
    offset: int
    block_count: int


@dataclass(frozen=True)
class PsarcInfo:
    version: bytes
    compression: bytes
    block_size: int
    flags: int
    toc_length: int
    block_sizes: tuple[int, ...]
    entries: tuple[PsarcEntry, ...]
    archive_size: int


def _read_at(stream: BinaryIO, offset: int, length: int, total_size: int) -> bytes:
    if offset < 0 or length < 0 or offset + length > total_size:
        raise PsarcError("PSARC structure points outside the archive")
    stream.seek(offset)
    data = stream.read(length)
    if len(data) != length:
        raise PsarcError("PSARC data is truncated")
    return data


def _u40(data: bytes) -> int:
    if len(data) != 5:
        raise PsarcError("Invalid 40-bit PSARC field")
    return int.from_bytes(data, "big")


def _safe_manifest_path(path: str, flags: int) -> str:
    if not path or len(path) > 1024 or "\x00" in path or any(ord(ch) < 32 for ch in path):
        raise PsarcError("Manifest contains an invalid path")
    if "\\" in path:
        raise PsarcError("Manifest paths must use forward slashes")
    check = path[1:] if (flags & 0x02 and path.startswith("/")) else path
    if check.startswith("/") or any(part in ("", ".", "..") for part in check.split("/")):
        raise PsarcError("Manifest path is absolute or contains traversal components")
    if any(len(part) > 255 for part in check.split("/")):
        raise PsarcError("Manifest path component is too long")
    return path


def _stored_block_size(value: int, block_size: int) -> int:
    return block_size if value == 0 else value


def _entry_block_count(size: int, block_size: int) -> int:
    return math.ceil(size / block_size) if size else 0


def _extract_entry(
    stream: BinaryIO,
    info: PsarcInfo,
    entry: PsarcEntry,
    *,
    max_bytes: int = MAX_ENTRY_BYTES,
) -> bytes:
    if entry.uncompressed_size > max_bytes:
        raise PsarcError("PSARC entry exceeds the extraction size limit")
    if entry.block_count == 0:
        return b""
    if entry.first_block + entry.block_count > len(info.block_sizes):
        raise PsarcError("PSARC entry references missing block-size records")

    remaining = entry.uncompressed_size
    cursor = entry.offset
    output = bytearray()
    for index in range(entry.block_count):
        stored_size = _stored_block_size(info.block_sizes[entry.first_block + index], info.block_size)
        expected_size = min(info.block_size, remaining)
        if stored_size <= 0 or stored_size > info.block_size + 1024:
            raise PsarcError("PSARC block has an invalid stored size")
        block = _read_at(stream, cursor, stored_size, info.archive_size)
        cursor += stored_size
        if info.compression == b"zlib":
            # PSARC permits raw blocks inside a zlib archive. Their stored
            # length equals the expected uncompressed block length. For
            # compressed blocks, cap decompression before allocating output.
            if len(block) == expected_size:
                plain = block
            else:
                try:
                    decoder = zlib.decompressobj()
                    plain = decoder.decompress(block, expected_size + 1)
                except zlib.error:
                    raise PsarcError("PSARC zlib block is corrupt") from None
                if (
                    len(plain) != expected_size
                    or not decoder.eof
                    or decoder.unused_data
                    or decoder.unconsumed_tail
                ):
                    raise PsarcError("PSARC zlib block has invalid length or trailing data")
        elif info.compression == bytes(4):
            plain = block
        else:
            raise PsarcError("Only zlib and uncompressed PSARC archives are supported")
        if len(plain) != expected_size:
            raise PsarcError("PSARC block expands to an unexpected length")
        output.extend(plain)
        remaining -= expected_size
    if remaining:
        raise PsarcError("PSARC blocks do not cover the declared file length")
    return bytes(output)


def inspect_psarc(stream: BinaryIO) -> tuple[PsarcInfo, list[dict]]:
    stream.seek(0, 2)
    archive_size = stream.tell()
    if archive_size < 32 or archive_size > MAX_ARCHIVE_BYTES:
        raise PsarcError("PSARC archive size is outside the supported range")
    header = _read_at(stream, 0, 32, archive_size)
    if header[:4] != b"PSAR":
        raise PsarcError("PSARC magic was not found")

    version = header[4:8]
    compression = header[8:12]
    toc_length, entry_size, entry_count, block_size, flags = struct.unpack_from(">IIIII", header, 12)
    if entry_size != 30:
        raise PsarcError("Only 30-byte PSARC TOC entries are supported")
    if not 1 <= entry_count <= MAX_ENTRIES:
        raise PsarcError("PSARC entry count is outside the supported range")
    if not 1024 <= block_size <= 65536:
        raise PsarcError("PSARC block size must be between 1 KiB and 64 KiB")
    if flags & ~0x03:
        raise PsarcError("Encrypted or unknown PSARC archive flags are not supported")
    if compression not in (b"zlib", bytes(4)):
        raise PsarcError("Only zlib and uncompressed PSARC archives are supported")

    entries_end = 32 + entry_count * entry_size
    if toc_length < entries_end or toc_length > archive_size or (toc_length - entries_end) % 2:
        raise PsarcError("PSARC TOC and block-size table boundaries are invalid")
    block_count = (toc_length - entries_end) // 2
    if block_count > 1_000_000:
        raise PsarcError("PSARC block table exceeds the safety limit")

    raw_entries = _read_at(stream, 32, entry_count * entry_size, archive_size)
    raw_sizes = _read_at(stream, entries_end, block_count * 2, archive_size)
    block_sizes = tuple(struct.unpack_from(">H", raw_sizes, index * 2)[0] for index in range(block_count))
    if any(value and value > block_size + 1024 for value in block_sizes):
        raise PsarcError("PSARC block-size table contains an oversized stored block")

    parsed: list[tuple[bytes, int, int, int, int]] = []
    intervals: list[tuple[int, int]] = []
    total_uncompressed = 0
    for index in range(entry_count):
        record = raw_entries[index * entry_size:(index + 1) * entry_size]
        digest = record[:16]
        first_block = struct.unpack_from(">I", record, 16)[0]
        uncompressed_size = _u40(record[20:25])
        offset = _u40(record[25:30])
        if uncompressed_size > MAX_ENTRY_BYTES:
            raise PsarcError("A PSARC entry exceeds the 64 MiB per-file limit")
        count = _entry_block_count(uncompressed_size, block_size)
        if first_block + count > block_count:
            raise PsarcError("A PSARC entry references block-size records outside the table")
        if offset < toc_length or offset > archive_size:
            raise PsarcError("A PSARC entry data offset is outside the data region")
        stored_length = sum(_stored_block_size(block_sizes[first_block + n], block_size) for n in range(count))
        if offset + stored_length > archive_size:
            raise PsarcError("A PSARC entry data range exceeds the archive")
        if stored_length:
            intervals.append((offset, offset + stored_length))
        total_uncompressed += uncompressed_size
        if total_uncompressed > MAX_TOTAL_EXTRACTED_BYTES:
            raise PsarcError("PSARC expanded content exceeds the 256 MiB safety limit")
        parsed.append((digest, first_block, uncompressed_size, offset, count))

    intervals.sort()
    for previous, current in zip(intervals, intervals[1:]):
        if current[0] < previous[1]:
            raise PsarcError("PSARC entry data ranges overlap")

    provisional = [
        PsarcEntry("", digest, first, size, offset, count)
        for digest, first, size, offset, count in parsed
    ]
    info = PsarcInfo(version, compression, block_size, flags, toc_length, block_sizes, tuple(provisional), archive_size)
    manifest_entry = provisional[0]
    manifest = _extract_entry(stream, info, manifest_entry, max_bytes=MAX_MANIFEST_BYTES)
    try:
        names = manifest.decode("utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise PsarcError("PSARC manifest is not valid UTF-8") from exc
    if len(names) != entry_count - 1:
        raise PsarcError("PSARC manifest path count does not match the TOC")
    if any(not name for name in names):
        raise PsarcError("PSARC manifest contains an empty path")

    final_entries: list[PsarcEntry] = []
    seen: set[str] = set()
    output = []
    for index, entry in enumerate(provisional[1:], start=1):
        path = _safe_manifest_path(names[index - 1], flags)
        if path in seen:
            raise PsarcError("PSARC manifest contains duplicate paths")
        seen.add(path)
        digest = hashlib.md5(path.encode("utf-8")).digest()
        if digest != entry.digest:
            raise PsarcError("PSARC filename digest does not match the manifest")
        final_entries.append(PsarcEntry(path, entry.digest, entry.first_block, entry.uncompressed_size, entry.offset, entry.block_count))
        output.append({"path": path, "size": entry.uncompressed_size, "blocks": entry.block_count})
    info = PsarcInfo(version, compression, block_size, flags, toc_length, block_sizes, tuple(final_entries), archive_size)
    summary = {
        "version": f"{int.from_bytes(version[:2], 'big')}.{int.from_bytes(version[2:], 'big')}",
        "compression": "zlib" if compression == b"zlib" else "none",
        "block_size": block_size,
        "flags": flags,
        "file_count": len(final_entries),
        "files": output,
    }
    return info, summary


def extract_psarc_file(stream: BinaryIO, requested_path: str, *, max_bytes: int = MAX_ENTRY_BYTES) -> tuple[bytes, str]:
    info, _ = inspect_psarc(stream)
    _safe_manifest_path(requested_path, info.flags)
    entry = next((item for item in info.entries if item.path == requested_path), None)
    if entry is None:
        raise PsarcError("The requested PSARC path was not found")
    payload = _extract_entry(stream, info, entry, max_bytes=max_bytes)
    return payload, requested_path.rsplit("/", 1)[-1]


def rebuild_psarc(stream: BinaryIO, replacements: list[tuple[str, bytes]]) -> bytes:
    info, _ = inspect_psarc(stream)
    if not replacements or len(replacements) > MAX_ENTRIES:
        raise PsarcError("Provide between 1 and 10,000 PSARC replacement files")
    replacement_map: dict[str, bytes] = {}
    for path, content in replacements:
        _safe_manifest_path(path, info.flags)
        if path in replacement_map:
            raise PsarcError("Duplicate PSARC replacement path")
        if not isinstance(content, bytes) or len(content) > MAX_ENTRY_BYTES:
            raise PsarcError("PSARC replacement is invalid or exceeds 64 MiB")
        replacement_map[path] = content
    known = {entry.path for entry in info.entries}
    if not set(replacement_map).issubset(known):
        raise PsarcError("PSARC replacement path does not exist in the original archive")

    files: list[tuple[str, bytes]] = []
    total = 0
    for entry in info.entries:
        payload = replacement_map.get(entry.path)
        if payload is None:
            payload = _extract_entry(stream, info, entry)
        total += len(payload)
        if total > MAX_REBUILD_TOTAL_BYTES:
            raise PsarcError("Rebuild input exceeds the 128 MiB safety limit")
        files.append((entry.path, payload))
    rebuilt = build_psarc(files, info.block_size, info.flags, info.version)
    # Re-open and extract every entry to validate the generated archive.
    check_info, _ = inspect_psarc(io.BytesIO(rebuilt))
    check_stream = io.BytesIO(rebuilt)
    for path, expected in files:
        checked_entry = next((item for item in check_info.entries if item.path == path), None)
        if checked_entry is None:
            raise PsarcError("Rebuilt PSARC lost an expected entry")
        actual = _extract_entry(check_stream, check_info, checked_entry)
        if actual != expected:
            raise PsarcError("Rebuilt PSARC failed its content round-trip validation")
    return rebuilt


def build_psarc(files: list[tuple[str, bytes]], block_size: int = 65536, flags: int = 0, version: bytes = b"\x00\x01\x00\x04") -> bytes:
    if not files or len(files) > MAX_ENTRIES - 1:
        raise PsarcError("Provide between 1 and 9,999 PSARC files")
    if not 1024 <= block_size <= 65536 or flags & ~0x03:
        raise PsarcError("Unsupported PSARC block size or flags")
    seen: set[str] = set()
    normalized: list[tuple[str, bytes]] = []
    total = 0
    for path, content in files:
        _safe_manifest_path(path, flags)
        if path in seen:
            raise PsarcError("Duplicate PSARC file path")
        seen.add(path)
        if not isinstance(content, bytes) or len(content) > MAX_ENTRY_BYTES:
            raise PsarcError("PSARC file is invalid or exceeds 64 MiB")
        total += len(content)
        if total > MAX_TOTAL_EXTRACTED_BYTES:
            raise PsarcError("PSARC content exceeds the 256 MiB safety limit")
        normalized.append((path, content))

    manifest = "\n".join(path for path, _ in normalized).encode("utf-8")
    all_files = [("", manifest), *normalized]
    encoded_by_file: list[list[bytes]] = []
    sizes: list[int] = []
    first_blocks: list[int] = []
    block_index = 0
    for _, content in all_files:
        first_blocks.append(block_index)
        chunks = [content[offset:offset + block_size] for offset in range(0, len(content), block_size)]
        encoded: list[bytes] = []
        for chunk in chunks:
            compressed = zlib.compress(chunk, 9) if chunk else b""
            stored = compressed if compressed and len(compressed) < len(chunk) else chunk
            encoded.append(stored)
            size_value = 0 if len(stored) == block_size == 65536 else len(stored)
            if size_value > 0xFFFF:
                raise PsarcError("A PSARC compressed block does not fit its size field")
            sizes.append(size_value)
            block_index += 1
        encoded_by_file.append(encoded)

    entry_count = len(all_files)
    toc_length = 32 + entry_count * 30 + len(sizes) * 2
    cursor = toc_length
    offsets: list[int] = []
    data_blocks: list[bytes] = []
    for blocks in encoded_by_file:
        offsets.append(cursor)
        for block in blocks:
            data_blocks.append(block)
            cursor += len(block)

    toc = bytearray()
    for index, (path, content) in enumerate(all_files):
        digest = bytes(16) if index == 0 else hashlib.md5(path.encode("utf-8")).digest()
        toc.extend(digest)
        toc.extend(struct.pack(">I", first_blocks[index]))
        toc.extend(len(content).to_bytes(5, "big"))
        toc.extend(offsets[index].to_bytes(5, "big"))
    block_table = b"".join(struct.pack(">H", value) for value in sizes)
    header = struct.pack(">4s4s4sIIIII", b"PSAR", version, b"zlib", toc_length, 30, entry_count, block_size, flags)
    return header + bytes(toc) + block_table + b"".join(data_blocks)
