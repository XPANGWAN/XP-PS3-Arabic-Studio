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
- Experimental read-only ISO-9660/UDF descriptor reader: volume recognition, anchor validation, bounded main VDS scan, and initial PVD/partition/LVD metadata.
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

The API runs separately from GitHub Pages. It exposes `/health`, `/api/v1/capabilities`, and `POST /api/v1/inspect-sfo`. Request bodies are limited to 6 MiB; the SFO parser accepts files up to 4 MiB. Set `XP_ALLOWED_ORIGINS` to a comma-separated list of exact frontend origins; CORS is deny-by-default. The API is not deployed and must not be publicly exposed until authentication, rate limits, quotas, and monitoring are configured.

## Important support boundaries

The ISO/UDF reader currently follows the main UDF Volume Descriptor Sequence and reports initial volume/partition metadata. It does **not** yet read the File Set Descriptor or directory/file entries, extract files, support all UDF 2.50 features, decrypt game data, rebuild PSARC, or create PKG files. Each next format layer must be implemented and tested before being marked ready.

Original game files should remain untouched. Work on copies and avoid committing copyrighted game images or proprietary game assets.
