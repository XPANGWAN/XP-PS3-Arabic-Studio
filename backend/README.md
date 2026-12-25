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

`app/iso_inspect.py` now performs bounded, read-only descriptor discovery:

1. Scans the standard volume recognition sequence for ISO-9660 and UDF markers.
2. Checks UDF Anchor Volume Descriptor Pointers and their tag checksums.
3. Follows the anchor's main Volume Descriptor Sequence (VDS), capped at 4 MiB and 2,048 descriptors.
4. Validates descriptor tag checksum, descriptor CRC, and recorded logical location.
5. Reports Primary Volume Descriptor identity, Partition Descriptor geometry, Logical Volume Descriptor identifiers, and bounded Type 1 partition maps.\n6. Resolves and validates the File Set Descriptor (FSD) through its physical partition map, then reports the file-set identifier and root-directory ICB reference.\n7. Validates the root directory File Entry / Extended File Entry and parses bounded short, long, and extended allocation descriptor records.\n8. Reads recorded root-directory extents through supported Type 1 physical maps and parses File Identifier Descriptors (FID), validating tag CRC, logical location, record boundaries, and CS0 names.

This is **not** yet a complete UDF 2.50 filesystem reader. It does not follow child ICBs, recursively traverse subdirectories, extract files, decrypt content, or modify an image. FSD, root ICB, and directory extent resolution currently support only 2048-byte logical blocks and Type 1 physical partition maps. Directory data is capped at 4 MiB and 10,000 FID records; embedded directory data and non-recorded/continuation extents are not yet parsed. Synthetic tests validate the descriptor chain only; compatibility with real PS3 retail images remains unverified until tested with lawful user-owned samples.

The parser accepts a seekable binary stream and reads only the sectors it needs; it does not load the entire ISO into memory.

## Security before public hosting

The API is not deployed. Before public exposure, add authentication, per-user rate limits/quotas, operational monitoring, and a deployment-specific request timeout. CORS is not authentication. Never commit copyrighted disc images or proprietary game files.
