"""Safe inventory and supported text extraction from XP PSARC ZIP exports."""
from __future__ import annotations

import csv
import io
import json
import stat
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
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("ZIP contains path traversal or invalid path segments")
    normalized = PurePosixPath(name).as_posix()
    if normalized in {"", "."}:
        raise ValueError("ZIP contains an invalid path")
    return normalized.rstrip("/")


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


def _add_string(output: list[dict[str, Any]], path: str, key: str, value: str) -> None:
    value = value.strip()
    if value and len(output) < MAX_SCAN_STRINGS:
        output.append({"path": path, "key": key, "text": value[:4000]})


def _extract_supported_text(path: str, payload: bytes, output: list[dict[str, Any]]) -> str:
    ext = Path(path).suffix.lower()
    if ext not in {".xml", ".json", ".txt", ".csv"}:
        return "not_supported"
    try:
        source = payload.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError:
        return "non_utf8_skipped"

    before = len(output)
    remaining = MAX_SCAN_STRINGS_PER_FILE

    def add(key: str, value: Any) -> None:
        nonlocal remaining
        if remaining > 0 and isinstance(value, str):
            _add_string(output, path, key, value)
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

        def walk(value: Any, pointer: str = "") -> None:
            if remaining <= 0:
                return
            if isinstance(value, str):
                add(pointer or "/", value)
            elif isinstance(value, list):
                for index, child in enumerate(value):
                    walk(child, f"{pointer}/{index}")
            elif isinstance(value, dict):
                for key, child in value.items():
                    escaped = str(key).replace("~", "~0").replace("/", "~1")
                    walk(child, f"{pointer}/{escaped}")

        walk(data)
    else:
        import xml.etree.ElementTree as ET
        root = ET.fromstring(source)

        def walk_xml(node: ET.Element, location: str) -> None:
            if remaining <= 0:
                return
            if node.text:
                add(location, node.text)
            counts: Counter[str] = Counter()
            for child in list(node):
                counts[child.tag] += 1
                walk_xml(child, f"{location}/{child.tag}[{counts[child.tag]}]")
                if remaining <= 0:
                    return
            if node.tail:
                add(location + "/tail", node.tail)

        walk_xml(root, "/" + root.tag)

    return "extracted" if len(output) > before else "no_strings"


def scan_extracted_zip(source: Path) -> dict[str, Any]:
    """Validate a ZIP inventory and extract strings only from supported UTF-8 text formats."""
    try:
        archive = zipfile.ZipFile(source, "r")
    except (OSError, zipfile.BadZipFile) as exc:
        raise ValueError("Uploaded file is not a valid ZIP archive") from exc

    resources: list[dict[str, Any]] = []
    strings: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    seen: set[str] = set()
    total_size = 0
    total_files = 0
    text_files_scanned = 0
    text_files_skipped = 0

    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_SCAN_ENTRIES:
            raise ValueError("ZIP contains more entries than the scanner limit")
        for info in infos:
            if info.is_dir():
                directory_name = info.filename.rstrip("/")
                if directory_name:
                    _safe_zip_path(directory_name)
                continue
            path = _safe_zip_path(info.filename)
            identity = path.casefold()
            if identity in seen:
                raise ValueError("ZIP contains duplicate paths")
            seen.add(identity)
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
                        row["text_status"] = _extract_supported_text(path, payload, strings)
                        text_files_scanned += 1
                    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, zipfile.BadZipFile, csv.Error, RecursionError):
                        row["text_status"] = "parse_error"
                        text_files_skipped += 1
                else:
                    row["text_status"] = "over_text_limit"
                    text_files_skipped += 1
            if len(resources) < MAX_SCAN_REPORT_ROWS:
                resources.append(row)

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
        "text_strings_total": len(strings),
        "text_strings_truncated": len(strings) > MAX_SCAN_REPORT_ROWS,
        "text_extraction_formats": ["UTF-8 XML", "UTF-8 JSON", "UTF-8 TXT", "UTF-8 CSV"],
        "limitations": [
            "This is an inventory scanner, not a decoder for proprietary game resource formats.",
            "Only UTF-8 XML, JSON, TXT, and CSV are parsed for text.",
            "Fonts, images, audio, archives, and unknown files are classified but not decoded.",
            "No files are modified and no PSARC is rebuilt.",
        ],
    }
