# Backend processing service

This FastAPI service is separate from the static GitHub Pages frontend.

## Local run

```bash
cd backend
python -m venv .venv
pip install -r requirements.txt
uvicorn app.main:app --reload
```

## Endpoints

- `GET /health`
- `GET /api/v1/capabilities`
- `POST /api/v1/inspect-sfo` — JSON body with `content_base64`; read-only PARAM.SFO parser, maximum 4 MiB decoded file.
- Request bodies are capped at 6 MiB before JSON parsing. The encoded SFO field is also length-bounded.
- CORS is deny-by-default. Set `XP_ALLOWED_ORIGINS` to exact comma-separated frontend origins.

## PS3 disc-image reader status

`app/iso_inspect.py` is an experimental, read-only metadata probe. It reads 2048-byte sectors, checks the ISO-9660 Primary Volume Descriptor location, scans the Volume Recognition Sequence for BEA01/NSR02/NSR03/TEA01, and inspects UDF Anchor Volume Descriptor Pointers at the standard locations. It does **not** validate an entire UDF 2.50 volume, follow descriptor sequences, traverse directories, extract files, decrypt content, or modify an image.

The probe accepts a seekable binary stream and reads only a small number of sectors; it does not load the entire ISO into memory. Tests use synthetic fixtures only. Real PS3 image compatibility remains unverified until tested against lawful user-owned samples.

## Security before public hosting

The API is not deployed. Before public exposure, add authentication, per-user rate limits/quotas, operational monitoring, and a deployment-specific request timeout. CORS is not authentication. Never commit copyrighted disc images or proprietary game files.
