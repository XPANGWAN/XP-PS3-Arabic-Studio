"""Restricted PS3 debug GameData patch-package writer.

This creates a CFW-oriented update package containing only replacement data
under USRDIR. It is not a retail NPDRM package and does not rebuild a disc ISO.
"""
from __future__ import annotations

import hashlib
import re
import struct
from dataclasses import dataclass


MAX_FILES = 500
MAX_FILE_BYTES = 128 * 1024 * 1024
MAX_TOTAL_BYTES = 128 * 1024 * 1024
PKG_HEADER_SIZE = 0x80
PKG_DATA_OFFSET = 0x140
PKG_TRAILER_SIZE = 0x60
CONTENT_ID_SUFFIX = "_00-0000000000000000"


class PkgBuildError(ValueError):
    pass


@dataclass(frozen=True)
class _Entry:
    path: str
    path_bytes: bytes
    data: bytes
    flags: int


def _align16(value: int) -> int:
    return (value + 15) & ~15


def _key_context(seed: bytes) -> bytearray:
    if len(seed) != 16:
        raise PkgBuildError("Invalid package digest seed")
    return bytearray(seed[:8] + seed[:8] + seed[8:] + seed[8:] + bytes(32))


def _crypt_advance(context: bytearray, payload: bytes) -> bytes:
    """Apply the debug-PKG SHA-1 counter stream and advance its context."""
    output = bytearray(len(payload))
    for offset in range(0, len(payload), 16):
        mask = hashlib.sha1(context[:64]).digest()
        block = payload[offset:offset + 16]
        for index, value in enumerate(block):
            output[offset + index] = value ^ mask[index]
        counter = int.from_bytes(context[56:64], "big")
        context[56:64] = ((counter + 1) & 0xFFFFFFFFFFFFFFFF).to_bytes(8, "big")
    return bytes(output)


def _normalise_patch_path(value: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 1024:
        raise PkgBuildError("Each package path must be a non-empty relative path")
    if "\\" in value or value.startswith("/") or any(ord(ch) < 32 for ch in value):
        raise PkgBuildError("Absolute paths, backslashes, and control characters are not allowed")
    path = value
    prefix = "PS3_GAME/"
    if path[:len(prefix)].casefold() == prefix.casefold():
        path = path[len(prefix):]
    parts = path.split("/")
    if any(not part or part in (".", "..") or len(part) > 255 for part in parts):
        raise PkgBuildError("A package path contains an invalid path component")
    if len(parts) < 2 or parts[0].casefold() != "usrdir":
        raise PkgBuildError("Translation patch files must be located under PS3_GAME/USRDIR")
    parts[0] = "USRDIR"
    filename = parts[-1].casefold()
    if filename == "eboot.bin" or filename.endswith((".self", ".sprx", ".edat", ".rap", ".rif", ".pkg", ".iso", ".elf", ".dll", ".so")):
        raise PkgBuildError("Executable, license, and package files are not accepted in a translation patch")
    return "/".join(parts)


def _prepare_entries(files: list[tuple[str, bytes]]) -> list[_Entry]:
    if not files or len(files) > MAX_FILES:
        raise PkgBuildError(f"Provide between 1 and {MAX_FILES} patch files")
    entries: list[_Entry] = []
    seen: set[str] = set()
    total = 0
    for path, content in files:
        normalized = _normalise_patch_path(path)
        if normalized in seen:
            raise PkgBuildError(f"Duplicate package path: {normalized}")
        seen.add(normalized)
        if not isinstance(content, bytes) or not content:
            raise PkgBuildError(f"Empty or invalid resource file: {normalized}")
        if len(content) > MAX_FILE_BYTES:
            raise PkgBuildError(f"Resource exceeds the 128 MiB per-file limit: {normalized}")
        total += len(content)
        if total > MAX_TOTAL_BYTES:
            raise PkgBuildError("Combined patch data exceeds the 128 MiB limit")
        entries.append(_Entry(normalized, normalized.encode("utf-8"), content, 0x80000003))

    directories: set[str] = set()
    for entry in entries:
        parent = entry.path.rpartition("/")[0]
        while parent:
            directories.add(parent)
            parent = parent.rpartition("/")[0]
    if len(directories) + len(entries) > 4096:
        raise PkgBuildError("The package contains too many directory entries")
    dir_entries = [
        _Entry(path, path.encode("utf-8"), b"", 0x80000004)
        for path in sorted(directories)
    ]
    return dir_entries + sorted(entries, key=lambda item: item.path)


def build_debug_game_data_patch_pkg(title_id: str, files: list[tuple[str, bytes]]) -> bytes:
    """Build a debug GameData PKG targeting a game's installed USRDIR folder."""
    if not isinstance(title_id, str) or not re.fullmatch(r"[A-Z0-9]{9}", title_id.upper()):
        raise PkgBuildError("Title ID must contain exactly 9 letters or digits")
    title_id = title_id.upper()
    entries = _prepare_entries(files)
    count = len(entries)

    name_cursor = 0x20 * count
    name_offsets: list[int] = []
    for entry in entries:
        name_offsets.append(name_cursor)
        name_cursor += _align16(len(entry.path_bytes))

    data_cursor = name_cursor
    data_offsets: list[int] = []
    for entry in entries:
        data_offsets.append(data_cursor)
        data_cursor += _align16(len(entry.data))

    table = bytearray()
    for entry, name_offset, data_offset in zip(entries, name_offsets, data_offsets):
        table.extend(struct.pack(
            ">IIQQII",
            name_offset,
            len(entry.path_bytes),
            data_offset,
            len(entry.data),
            entry.flags,
            0,
        ))
    for entry in entries:
        table.extend(entry.path_bytes)
        table.extend(bytes(_align16(len(entry.path_bytes)) - len(entry.path_bytes)))

    data_size = len(table) + sum(_align16(len(entry.data)) for entry in entries)
    total_size = data_size + 0x1A0
    content_id = f"CUSTOM-{title_id}{CONTENT_ID_SUFFIX}".encode("ascii")
    if len(content_id) > 0x30:
        raise PkgBuildError("Generated content ID exceeds the PS3 header field")

    def pack_header(qa_digest: bytes, klicensee: bytes, cid: bytes) -> bytes:
        return (
            struct.pack(
                ">IHHIIIIQQQ",
                0x7F504B47,  # PKG magic
                0,            # debug / non-finalized revision
                1,            # PS3 platform
                0xC0, 5, 0x80, count,
                total_size, PKG_DATA_OFFSET, data_size,
            )
            + cid.ljust(0x30, b"\x00")
            + qa_digest
            + klicensee
        )

    empty_header = pack_header(bytes(16), bytes(16), bytes(0x30))
    qa_digest = hashlib.sha1(bytes(table) + empty_header + bytes(table)).digest()[:16]
    license_context = _key_context(qa_digest)
    license_context[56:64] = b"\xff" * 8
    klicensee = _crypt_advance(license_context, bytes(16))
    header = pack_header(qa_digest, klicensee, content_id)
    header_sha = hashlib.sha1(header).digest()[3:19]

    # PS3 NPDRM metadata for a debug GameData package.
    metadata = struct.pack(
        ">11IHHfIIHH",
        1, 4, 3, 2,
        4, 4, 3, 4,
        8, 4, 8,
        0, 0,
        float(data_size),
        5, 4,
        0x1061, 0,
    )
    if len(metadata) != 0x40:
        raise PkgBuildError("Internal metadata layout error")
    metadata_sha = hashlib.sha1(metadata).digest()[3:19]
    metadata_pad = bytes(0x30)
    metadata_enc1 = _crypt_advance(_key_context(metadata_sha), metadata_pad)
    metadata_enc2 = _crypt_advance(_key_context(header_sha), metadata_enc1)

    file_context = _key_context(qa_digest)
    output = bytearray()
    output.extend(header)
    output.extend(header_sha)
    output.extend(metadata_enc2)
    output.extend(metadata)
    output.extend(metadata_sha)
    output.extend(metadata_enc1)
    output.extend(_crypt_advance(file_context, bytes(table)))

    for entry in entries:
        if entry.data:
            output.extend(_crypt_advance(file_context, entry.data))
            output.extend(bytes(_align16(len(entry.data)) - len(entry.data)))

    output.extend(bytes(PKG_TRAILER_SIZE))
    if len(output) != total_size:
        raise PkgBuildError("Generated PKG size does not match its header")
    return bytes(output)
