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
Read-only PARAM.SFO inspection: `POST /api/v1/inspect-sfo` with JSON body `{"content_base64":"..."}`. The endpoint accepts Base64 SFO data up to 4 MiB and returns parsed metadata; it does not modify files or traverse ISO images.  
Capability registry: `GET /api/v1/capabilities`

No ISO extraction, UDF traversal, SFO editing, PSARC repacking, or PKG building is exposed by this initial service. Those handlers must be implemented and validated against lawful test fixtures before being advertised as available. CORS is deny-by-default; configure an explicit allowlist before connecting a deployed frontend.
