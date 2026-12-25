# XP PS3 Arabic Studio

A fresh web application foundation for managing PlayStation 3 Arabic-localization projects.

## Current foundation

- Responsive React + TypeScript web interface.
- Independent game projects stored locally in the browser.
- Translation editor with automatic local persistence.
- Project JSON import/export and translation CSV import/export.
- Placeholder-token comparison to flag likely broken variables during translation.
- Read-only first-pass inspection for JSON, XML, TXT, CSV and SRT.
- Bounds-checked, read-only PARAM.SFO parser in the separate FastAPI service.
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

The API runs separately from GitHub Pages. It exposes `/health`, `/api/v1/capabilities`, `POST /api/v1/inspect-sfo`, and `POST /api/v1/inspect-disc-image` (multipart field `file`, streaming upload capped at 64 GiB). The SFO parser accepts files up to 4 MiB. The disc-image endpoint performs read-only inspection only; it does not extract or rewrite files. Set `XP_ALLOWED_ORIGINS` to a comma-separated list of exact frontend origins; CORS is deny-by-default. The API is not deployed and must not be publicly exposed until authentication, rate limits, quotas, and monitoring are configured.

## Important support boundaries

The ISO/UDF parser currently reads the main UDF Volume Descriptor Sequence, resolves supported Type 1 physical partition maps, parses the File Set Descriptor and root File Entry, and lists directory entries with bounded recursion. It supports only 2048-byte logical blocks and recorded extents through Type 1 maps. It does **not** extract file contents, decrypt game data, support all UDF 2.50 layouts, rebuild PSARC, or create PKG files. The tests use synthetic images; compatibility with real retail PS3 images is not yet verified.

Original game files should remain untouched. Work on copies and avoid committing copyrighted game images or proprietary game assets.
