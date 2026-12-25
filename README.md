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
- Restricted debug GameData patch-PKG builder for replacement files under a game’s `USRDIR` folder.
- Bounds-checked, read-only PARAM.SFO parser running locally in the browser (no API service or upload required).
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

The API runs separately from GitHub Pages. It exposes `/health`, `/api/v1/capabilities`, `POST /api/v1/inspect-sfo`, `POST /api/v1/inspect-disc-image`, `POST /api/v1/extract-disc-file`, and `POST /api/v1/build-translation-pkg`, `POST /api/v1/inspect-psarc`, `POST /api/v1/extract-psarc-file`, and `POST /api/v1/rebuild-psarc`. Single-file extraction is capped at 32 MiB; the disc-image upload limit is 64 GiB. Patch-package input is capped at 128 MiB total. Set `XP_ALLOWED_ORIGINS` to a comma-separated list of exact frontend origins; CORS is deny-by-default. The backend includes API-key authentication (`XP_API_KEY`), production startup checks, and a basic per-IP rate limit. A Dockerfile and `render.yaml` blueprint are included for hosting; the service is **not deployed automatically** by GitHub Pages. To connect it, deploy the Render blueprint, copy the generated `XP_API_KEY` and service URL into the website’s “فاحص الملفات” settings, and keep `XP_ALLOWED_ORIGINS` set to the exact site origin. Review hosting memory, upload quotas, and costs before accepting large archives.

## Deploy the processing engine

The backend can be deployed separately from GitHub Pages using the included Render Blueprint. Follow [the phone-friendly deployment guide](docs/BACKEND_DEPLOYMENT.md). The API is not live until that service is created and its URL/API key are entered in the website.

## Important support boundaries

The ISO/UDF parser currently reads the main UDF Volume Descriptor Sequence, resolves supported Type 1 physical partition maps, parses the File Set Descriptor and root File Entry, and lists directory entries with bounded recursion. It supports only 2048-byte logical blocks. Single-file extraction supports regular files with embedded data or recorded extents through Type 1 physical maps, capped at 32 MiB; sparse, unrecorded, continuation, virtual, and metadata-partition extents are rejected. It does not decrypt game data or support all UDF 2.50 layouts.

The PKG builder creates a **debug GameData patch package**, not a retail NPDRM package or a complete PKG conversion of a Blu-ray game. It accepts only replacement resources under `PS3_GAME/USRDIR`, creates a package targeting `/dev_hdd0/game/<TITLE_ID>/USRDIR` for the matching installed GameData title, and excludes executables and license files. It does not patch Blu-ray disc contents or `/dev_hdd0/GAMES` backup folders. It is intended for compatible CFW-oriented systems; HEN support and physical-console installation have not been verified. It does not rewrite the original ISO. The PSARC engine can inspect, extract, and rebuild common unencrypted zlib archives with 30-byte TOC entries and round-trip checks; encrypted and LZMA variants are rejected. Synthetic fixtures do not establish compatibility with every commercial archive.

The tests use synthetic images and package fixtures; compatibility with real retail PS3 images and actual console installation is not yet verified.

Original game files should remain untouched. Work on copies and avoid committing copyrighted game images or proprietary game assets.
