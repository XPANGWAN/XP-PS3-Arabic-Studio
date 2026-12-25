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
- Experimental read-only ISO-9660/UDF descriptor discovery using bounded sector reads; not a complete UDF filesystem reader.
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

The ISO/UDF probe currently discovers standard volume descriptors and UDF recognition markers only. It does **not** provide complete PS3 ISO/UDF 2.50 traversal or extraction, game decryption, universal resource editing, PSARC repacking, or PKG creation. Each format adapter must be implemented, tested with lawful fixtures, and pass integrity checks before it is marked ready.

Original game files should remain untouched. Work on copies and avoid committing copyrighted game images or proprietary game assets.
