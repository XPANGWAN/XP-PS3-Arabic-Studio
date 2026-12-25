# XP PS3 Arabic Studio

A fresh web application foundation for managing PlayStation 3 Arabic-localization projects.

## Current foundation

- Responsive React + TypeScript web interface.
- Independent game projects stored locally in the browser.
- Translation editor with automatic local persistence.
- Project JSON import/export and translation CSV import/export.
- Placeholder-token comparison to flag likely broken variables during translation.
- Read-only first-pass inspection for JSON, XML, TXT, CSV and SRT.
- Honest identification of ISO, SFO and PSARC file types without claiming unsupported extraction or rebuilding.
- Separate FastAPI service with health/capability endpoints and a bounded, read-only PARAM.SFO parser.
- GitHub Actions checks for frontend and backend.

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

The API runs separately from GitHub Pages. It exposes `/health`, `/api/v1/capabilities`, and `POST /api/v1/inspect-sfo` (Base64 request field `content_base64`, maximum 4 MiB). The SFO parser is read-only and does not inspect ISO/UDF images. Set `XP_ALLOWED_ORIGINS` to a comma-separated list of exact frontend origins; it is deny-by-default when unset. Do not publicly expose the API until authentication, rate limits, request-size limits and storage quotas are configured.

## Important support boundaries

This foundation does **not** claim full PS3 ISO/UDF extraction, game decryption, universal resource editing, PSARC repacking, or PKG creation. Each format adapter must be implemented, tested with lawful fixtures, and pass round-trip/integrity checks before it is marked ready.

Original game files should remain untouched. Work on copies and avoid committing copyrighted game images or proprietary game assets.
