"""Safe inventory and bounded text extraction from XP PSARC ZIP exports."""
from __future__ import annotations

import csv
import io
import json
import stat
import unicodedata
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any

MAX_SCAN_ENTRIES = 200_000
MAX_SCAN_EXPANDED_BYTES = 8 * 1024 * 1024 * 1024
MAX_SCAN_FILE_BYTES = 512 * 1024 * 1024
MAX_SCAN_TEXT_FILE_BYTES = 5 * 1024 * 1024
MAX_SCAN_REPORT_ROWS = 5_000
MAX_SCAN_STRINGS = 50_000
MAX_SCAN_STRINGS_PER_FILE = 10_000
MAX_SCAN_PARSE_NODES_PER_FILE = MAX_SCAN_STRINGS_PER_FILE * 4

TEXT_EXTENSIONS = {".xml", ".json", ".txt", ".csv", ".ini", ".cfg", ".yaml", ".yml"}
FONT_EXTENSIONS = {".fnt", ".ttf", ".otf", ".otc"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".dds", ".gtf", ".gim", ".bmp", ".tga", ".gif"}
AUDIO_EXTENSIONS = {".at3", ".wav", ".mp3", ".ogg", ".vag", ".adx", ".aiff", ".flac"}
ARCHIVE_EXTENSIONS = {".psarc", ".zip", ".7z", ".rar", ".pak", ".arc"}


def _safe_zip_path(name: str) -> str:
    if not name or "\x00" in name or "\\" in name:
        raise ValueError("ZIP contains an empty or unsafe path")
    if name.startswith("/") or (len(name) >= 2 and name[1] == ":"):
        raise ValueError("ZIP contains an absolute path")
    parts = name.split("/")
    if parts and parts[-1] == "":
        parts = parts[:-1]
    if not parts or any(part in {"", ".", ".."} for part in parts):
        raise ValueError("ZIP contains path traversal or invalid path segments")
    normalized = unicodedata.normalize("NFC", PurePosixPath("/".join(parts)).as_posix())
    if normalized in {"", "."}:
        raise ValueError("ZIP contains an invalid path")
    return normalized


def _category(path: str) -> str:
    ext = Path(path).suffix.lower()
    if ext in TEXT_EXTENSIONS:
        return "text"
    if ext in FONT_EXTENSIONS:
        return "font"
    if ext in IMAGE_EXTENSIONS:
        return "image"
    if ext in AUDIO_EXTENSIONS:
        return "audio"
    if ext in ARCHIVE_EXTENSIONS:
        return "archive"
    return "unknown"


def _add_string(output: list[dict[str, Any]], stats: dict[str, int], path: str, key: str, value: str) -> None:
    value = value.strip()
    if not value:
        return
    stats["total"] += 1
    if len(output) < MAX_SCAN_STRINGS:
        output.append({"path": path, "key": key, "text": value[:4000]})


def _extract_supported_text(
    path: str, payload: bytes, output: list[dict[str, Any]], stats: dict[str, int]
) -> str:
    ext = Path(path).suffix.lower()
    if ext not in {".xml", ".json", ".txt", ".csv"}:
        return "not_supported"
    try:
        source = payload.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError:
        return "non_utf8_skipped"

    before = stats["total"]
    remaining = MAX_SCAN_STRINGS_PER_FILE

    def add(key: str, value: Any) -> None:
        nonlocal remaining
        if remaining > 0 and isinstance(value, str):
            _add_string(output, stats, path, key, value)
            remaining -= 1

    if ext == ".txt":
        for line_no, line in enumerate(source.splitlines(), 1):
            if remaining <= 0:
                break
            add(f"line:{line_no}", line)
    elif ext == ".csv":
        for row_no, row in enumerate(csv.reader(io.StringIO(source)), 1):
            if remaining <= 0:
                break
            for col_no, value in enumerate(row, 1):
                if remaining <= 0:
                    break
                add(f"row:{row_no}/column:{col_no}", value)
    elif ext == ".json":
        data = json.loads(source)
        stack: list[tuple[Any, str]] = [(data, "")]
        visited = 0
        while stack and remaining > 0:
            value, pointer = stack.pop()
            visited += 1
            if visited > MAX_SCAN_PARSE_NODES_PER_FILE:
                break
            if isinstance(value, str):
                add(pointer or "/", value)
            elif isinstance(value, list):
                for index in range(len(value) - 1, -1, -1):
                    stack.append((value[index], f"{pointer}/{index}"))
            elif isinstance(value, dict):
                for key, child in reversed(list(value.items())):
                    escaped = str(key).replace("~", "~0").replace("/", "~1")
                    stack.append((child, f"{pointer}/{escaped}"))
    else:
        import xml.etree.ElementTree as ET
        root = ET.fromstring(source)
        stack: list[tuple[ET.Element, str]] = [(root, "/" + str(root.tag))]
        visited = 0
        while stack and remaining > 0:
            node, location = stack.pop()
            visited += 1
            if visited > MAX_SCAN_STRINGS_PER_FILE * 4:
                break
            if node.text:
                add(location, node.text)
            children = list(node)
            counts: Counter[str] = Counter()
            indexed: list[tuple[ET.Element, str]] = []
            for child in children:
                counts[str(child.tag)] += 1
                indexed.append((child, f"{location}/{child.tag}[{counts[str(child.tag)]}]"))
            stack.extend(reversed(indexed))
            if node.tail and remaining > 0:
                add(location + "/tail", node.tail)

    return "extracted" if stats["total"] > before else "no_strings"


def _register_path(path: str, is_directory: bool, node_types: dict[str, str], explicit: set[str]) -> None:
    identity = path.casefold()
    if identity in explicit:
        raise ValueError("ZIP contains duplicate paths")
    explicit.add(identity)
    parts = path.split("/")
    for index in range(1, len(parts)):
        parent = "/".join(parts[:index]).casefold()
        if node_types.get(parent) == "file":
            raise ValueError("ZIP contains a file/directory path collision")
        node_types[parent] = "directory"
    existing = node_types.get(identity)
    expected = "directory" if is_directory else "file"
    if existing is not None and existing != expected:
        raise ValueError("ZIP contains a file/directory path collision")
    if not is_directory:
        prefix = identity + "/"
        if any(key.startswith(prefix) for key in node_types):
            raise ValueError("ZIP contains a file/directory path collision")
    node_types[identity] = expected


def scan_extracted_zip(source: Path) -> dict[str, Any]:
    """Validate a ZIP inventory and extract strings only from supported UTF-8 text formats."""
    try:
        archive = zipfile.ZipFile(source, "r")
    except (OSError, zipfile.BadZipFile) as exc:
        raise ValueError("Uploaded file is not a valid ZIP archive") from exc

    resources: list[dict[str, Any]] = []
    strings: list[dict[str, Any]] = []
    string_stats = {"total": 0}
    counts: Counter[str] = Counter()
    node_types: dict[str, str] = {}
    explicit: set[str] = set()
    total_size = 0
    total_files = 0
    text_files_scanned = 0
    text_files_skipped = 0

    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_SCAN_ENTRIES:
            raise ValueError("ZIP contains more entries than the scanner limit")
        for info in infos:
            is_directory = info.is_dir() or info.filename.endswith("/")
            path = _safe_zip_path(info.filename)
            _register_path(path, is_directory, node_types, explicit)
            if is_directory:
                continue
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ValueError("ZIP contains a symbolic link")
            if info.flag_bits & 0x1:
                raise ValueError("Encrypted ZIP entries are not supported")
            if info.file_size < 0 or info.file_size > MAX_SCAN_FILE_BYTES:
                raise ValueError("ZIP entry exceeds the 512 MiB scanner file limit")
            total_size += info.file_size
            if total_size > MAX_SCAN_EXPANDED_BYTES:
                raise ValueError("ZIP expanded size exceeds the 8 GiB scanner limit")
            total_files += 1
            category = _category(path)
            counts[category] += 1
            row = {"path": path, "size": info.file_size, "category": category, "text_status": "not_scanned"}
            if category == "text" and Path(path).suffix.lower() in {".xml", ".json", ".txt", ".csv"}:
                if info.file_size <= MAX_SCAN_TEXT_FILE_BYTES:
                    try:
                        payload = archive.read(info)
                        row["text_status"] = _extract_supported_text(path, payload, strings, string_stats)
                        text_files_scanned += 1
                        if row["text_status"] == "non_utf8_skipped":
                            text_files_skipped += 1
                    except (
                        UnicodeDecodeError, json.JSONDecodeError, ValueError, zipfile.BadZipFile,
                        csv.Error, RecursionError, RuntimeError, OSError, SyntaxError, EOFError, NotImplementedError,
                    ):
                        row["text_status"] = "parse_error"
                        text_files_skipped += 1
                else:
                    row["text_status"] = "over_text_limit"
                    text_files_skipped += 1
            if len(resources) < MAX_SCAN_REPORT_ROWS:
                resources.append(row)

    actual_strings = string_stats["total"]
    return {
        "format": "XP PSARC extracted ZIP resource scan",
        "file_count": total_files,
        "expanded_bytes": total_size,
        "category_counts": dict(counts),
        "text_files_scanned": text_files_scanned,
        "text_files_skipped": text_files_skipped,
        "resource_rows": resources,
        "resource_rows_truncated": total_files > len(resources),
        "text_strings": strings[:MAX_SCAN_REPORT_ROWS],
        "text_strings_total": actual_strings,
        "text_strings_omitted_by_limit": max(0, actual_strings - len(strings[:MAX_SCAN_REPORT_ROWS])),
        "text_strings_truncated": actual_strings > min(MAX_SCAN_STRINGS, MAX_SCAN_REPORT_ROWS),
        "text_extraction_formats": ["UTF-8 XML", "UTF-8 JSON", "UTF-8 TXT", "UTF-8 CSV"],
        "limitations": [
            "This is an inventory scanner, not a decoder for proprietary game resource formats.",
            "Only UTF-8 XML, JSON, TXT, and CSV are parsed for text.",
            "Fonts, images, audio, archives, and unknown files are classified but not decoded.",
            "No files are modified and no PSARC is rebuilt.",
        ],
    }
