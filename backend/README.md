# XP PS3 Arabic Studio API

This is a separate FastAPI processing-service foundation. GitHub Pages hosts only the static frontend and cannot run this API.

## Run locally

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Health: `GET /health`  
Capability registry: `GET /api/v1/capabilities`

No ISO extraction, UDF traversal, SFO editing, PSARC repacking, or PKG building is exposed by this initial service. Those handlers must be implemented and validated against lawful test fixtures before being advertised as available. CORS is deny-by-default; configure an explicit allowlist before connecting a deployed frontend.
