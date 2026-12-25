# XP PS3 Arabic Studio

A fresh web application foundation for managing PlayStation 3 Arabic-localization projects.

## Current foundation

- Responsive React + TypeScript web interface.
- Independent game projects stored locally in the browser.
- Translation editor with automatic local persistence.
- Staged TXT / JSON / CSV import with a review preview and explicit confirmation before adding entries.
- SubRip (`.srt`) subtitle import and export with cue numbering and timing preserved; TXT / JSON / SRT / PO / CSV text imports recognize UTF-8 and BOM-marked UTF-16LE/BE and reject undecodable input instead of silently replacing characters; GNU gettext (`.po`) singular-message import/export (plural entries are skipped rather than imported incorrectly); Arabic TXT export and a live translation-completion indicator.
- Project JSON import/export and translation CSV import/export.
- Placeholder-token comparison to flag likely broken variables during translation.
- First-pass inspection for JSON, XML, TXT, CSV and SRT.
- Game-resource workspace with UTF-8 / BOM-marked UTF-16LE/BE text editing, plus small binary resource preservation and export. Duplicate paths are skipped during import/extraction to prevent accidental duplicate resources or ambiguous rebuild replacements.
- Experimental browser-side UDF Type 1 inspection, bounded directory listing, and single-file extraction from supported recorded or embedded extents.
- Browser-side restricted debug GameData patch-PKG builder for replacement files under a game’s `USRDIR` folder; no API service required.
- Bounds-checked, read-only PARAM.SFO parser running locally in the browser (no API service or upload required); invalid UTF-8 string values are rejected rather than silently corrupted.
- Browser-side PSARC inspection, safe single-file extraction, and zlib rebuild with per-file round-trip validation; no API service required for these operations.
- After inspecting a disc image, the app reads `PS3_GAME/PARAM.SFO` when available and creates or reopens the matching game project using its title and Title ID. The disc inspector also offers bounded one-click batch extraction of supported text resources into that project's workspace (up to 100 ISO entries, 1 MiB per file, and 3 MiB total; UDF fallback is limited to 20 entries per batch).
- Browser-side ISO-9660 inspection supports both standard primary-volume names and Joliet UCS-2BE names, preferring the highest detected Joliet level; validates both-endian volume fields and every listed file/directory extent against the declared image size, plus bounded single-file extraction; experimental UDF Type 1 remains read-only and the optional API remains a fallback for unsupported images.
- Browser-side experimental UDF parser: tag checksum/CRC/location validation, Anchor/VDS, Type 1 partition mapping, FSD/root ICB, File Entry/FID parsing, bounded directory traversal, and extraction.
- GitHub Actions checks for frontend, backend, and Pages deployment.

## Run the frontend

```bash
npm install
npm run dev
```

Build: `npm run build`

## Run the API foundation

```bash
cd backend
python -m venv .venv
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The optional API remains available as a fallback for UDF layouts the browser parser does not support. ISO-9660, experimental UDF Type 1, PSARC, and PARAM.SFO operations run locally in the browser. The API runs separately from GitHub Pages and exposes `/health`, `/api/v1/capabilities`, `POST /api/v1/inspect-disc-image`, `POST /api/v1/extract-disc-file`, and `POST /api/v1/build-translation-pkg`. Single-file UDF extraction is capped at 32 MiB; the disc-image upload limit is 64 GiB. Patch-package input is capped at 128 MiB total. Production API deployment is optional and is not required for local project editing, PARAM.SFO inspection, or PSARC operations.

## GitHub-only progress

The site is deployed as static files on GitHub Pages. PARAM.SFO, ISO-9660 inspection/extraction, PSARC inspection/extraction/rebuild, and restricted debug GameData patch-PKG generation now execute in the browser. Experimental UDF Type 1 inspection/extraction now runs locally in the browser; the Python API remains available as a fallback and parity reference. The Render Blueprint is retained only as a fallback; no paid hosting service is required for the browser-side capabilities.

## Important support boundaries

The browser ISO-9660 parser reads the Primary Volume Descriptor, walks bounded directory trees, and extracts single files up to 32 MiB. It rejects interleaved and multi-extent files. The experimental browser and optional Python UDF parsers read the main UDF Volume Descriptor Sequence, resolve supported Type 1 physical partition maps, parse the File Set Descriptor and root File Entry, and lists directory entries with bounded recursion. It supports only 2048-byte logical blocks. Single-file extraction supports regular files with embedded data or recorded extents through Type 1 physical maps, capped at 32 MiB; sparse, unrecorded, continuation, virtual, and metadata-partition extents are rejected. It does not decrypt game data or support all UDF 2.50 layouts.

The PKG builder creates a **debug GameData patch package**, not a retail NPDRM package or a complete PKG conversion of a Blu-ray game. It accepts only replacement resources under `PS3_GAME/USRDIR`, creates a package targeting `/dev_hdd0/game/<TITLE_ID>/USRDIR` for the matching installed GameData title, and excludes executables and license files. It does not patch Blu-ray disc contents or `/dev_hdd0/GAMES` backup folders. It is intended for compatible CFW-oriented systems; HEN support and physical-console installation have not been verified. It does not rewrite the original ISO. The browser PSARC engine can inspect, extract, and rebuild common unencrypted zlib archives with 30-byte TOC entries and round-trip checks; encrypted and LZMA variants are rejected. Synthetic fixtures do not establish compatibility with every commercial archive.

The tests use synthetic images and package fixtures; compatibility with real retail PS3 images and actual console installation is not yet verified.

Original game files should remain untouched. Work on copies and avoid committing copyrighted game images or proprietary game assets.
