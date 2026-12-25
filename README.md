# XP PS3 Arabic Studio

A fresh web application foundation for managing PlayStation 3 Arabic-localization projects.

## Current foundation

- Responsive React + TypeScript web interface.
- Independent game projects stored locally in the browser.
- Translation editor with automatic local persistence.
- Project JSON import and export.
- Read-only first-pass inspection for JSON, XML, TXT, CSV and SRT.
- Honest identification of ISO, SFO and PSARC file types without claiming unsupported extraction or rebuilding.
- Separate FastAPI service foundation with health and capability endpoints.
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

The API runs separately from GitHub Pages. It currently exposes `/health` and `/api/v1/capabilities` only.

## Important support boundaries

This foundation does **not** claim full PS3 ISO/UDF extraction, game decryption, universal resource editing, PSARC repacking, or PKG creation. Each format adapter must be implemented, tested with lawful fixtures, and pass round-trip/integrity checks before it is marked ready.

Original game files should remain untouched. Work on copies and avoid committing copyrighted game images or proprietary game assets.
