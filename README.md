# XP PS3 Arabic Studio

A fresh web application foundation for managing PlayStation 3 Arabic-localization projects.

## Current foundation

- Responsive React + TypeScript web interface.
- Independent game projects stored locally in the browser.
- Translation editor with automatic local persistence.
- Project JSON import/export and translation CSV import/export.
- Placeholder-token comparison to flag likely broken variables during translation.
- First-pass inspection for JSON, XML, TXT, CSV and SRT.
- Game-resource workspace with UTF-8 / BOM-marked UTF-16LE/BE text editing, plus small binary resource preservation and export.
- Experimental single-file extraction from supported UDF Type 1 recorded or embedded extents.
- Browser-side restricted debug GameData patch-PKG builder for replacement files under a game’s `USRDIR` folder; no API service required.
- Bounds-checked, read-only PARAM.SFO parser running locally in the browser (no API service or upload required).
- Browser-side PSARC inspection, safe single-file extraction, and zlib rebuild with per-file round-trip validation; no API service required for these operations.
- Browser-side ISO-9660 volume and directory inspection plus bounded single-file extraction; UDF-only layouts can still use the optional API fallback.
- Experimental read-only ISO-9660/UDF parser module: descriptor validation, Type 1 partition mapping, FSD/root ICB inspection, File Entry metadata, FID names, and bounded directory listing with loop/depth limits.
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

The optional API remains available for UDF-only inspection/extraction only. ISO-9660, PSARC, and PARAM.SFO operations now run locally in the browser. The API runs separately from GitHub Pages and exposes `/health`, `/api/v1/capabilities`, `POST /api/v1/inspect-disc-image`, `POST /api/v1/extract-disc-file`, and `POST /api/v1/build-translation-pkg`. Single-file UDF extraction is capped at 32 MiB; the disc-image upload limit is 64 GiB. Patch-package input is capped at 128 MiB total. Production API deployment is optional and is not required for local project editing, PARAM.SFO inspection, or PSARC operations.

## GitHub-only progress

The site is deployed as static files on GitHub Pages. PARAM.SFO, ISO-9660 inspection/extraction, PSARC inspection/extraction/rebuild, and restricted debug GameData patch-PKG generation now execute in the browser. UDF-only inspection/extraction still uses the optional Python API; debug GameData PKG generation now runs locally in the browser. The Render Blueprint is retained only as a fallback; no paid hosting service is required for the browser-side capabilities.

## Important support boundaries

The browser ISO-9660 parser reads the Primary Volume Descriptor, walks bounded directory trees, and extracts single files up to 32 MiB. It rejects interleaved and multi-extent files. The optional Python UDF parser reads the main UDF Volume Descriptor Sequence, resolves supported Type 1 physical partition maps, parses the File Set Descriptor and root File Entry, and lists directory entries with bounded recursion. It supports only 2048-byte logical blocks. Single-file extraction supports regular files with embedded data or recorded extents through Type 1 physical maps, capped at 32 MiB; sparse, unrecorded, continuation, virtual, and metadata-partition extents are rejected. It does not decrypt game data or support all UDF 2.50 layouts.

The PKG builder creates a **debug GameData patch package**, not a retail NPDRM package or a complete PKG conversion of a Blu-ray game. It accepts only replacement resources under `PS3_GAME/USRDIR`, creates a package targeting `/dev_hdd0/game/<TITLE_ID>/USRDIR` for the matching installed GameData title, and excludes executables and license files. It does not patch Blu-ray disc contents or `/dev_hdd0/GAMES` backup folders. It is intended for compatible CFW-oriented systems; HEN support and physical-console installation have not been verified. It does not rewrite the original ISO. The browser PSARC engine can inspect, extract, and rebuild common unencrypted zlib archives with 30-byte TOC entries and round-trip checks; encrypted and LZMA variants are rejected. Synthetic fixtures do not establish compatibility with every commercial archive.

The tests use synthetic images and package fixtures; compatibility with real retail PS3 images and actual console installation is not yet verified.

Original game files should remain untouched. Work on copies and avoid committing copyrighted game images or proprietary game assets.
