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
- `POST /api/v1/inspect-disc-image` — multipart upload using field `file`; bounded ISO/UDF metadata and directory inspection.
- `POST /api/v1/extract-disc-file` — multipart fields `file` (disc image) and `path` (relative UDF path); extracts one regular file up to 32 MiB and returns it as a download. Disc-image upload limit is 64 GiB.
- `POST /api/v1/build-translation-pkg` — multipart `title_id`, repeated `paths`, and repeated `files`; builds a debug GameData patch PKG from files under `USRDIR` only, capped at 128 MiB total.
- `POST /api/v1/inspect-psarc` — inspect a common PSARC archive and list manifest paths.
- `POST /api/v1/extract-psarc-file` — extract one path from a supported PSARC archive (64 MiB per file).
- `POST /api/v1/rebuild-psarc` — replace existing PSARC entries and rebuild a zlib archive with round-trip verification (128 MiB expanded rebuild limit).
- JSON request bodies are capped at 6 MiB before parsing. Disc-image uploads use a separate streaming limit and are not buffered in memory by the request-size middleware.
- CORS is deny-by-default. Set `XP_ALLOWED_ORIGINS` to exact comma-separated frontend origins.

## PS3 disc-image reader status

`app/iso_inspect.py` now performs bounded, read-only descriptor discovery:

1. Scans the standard volume recognition sequence for ISO-9660 and UDF markers.
2. Checks UDF Anchor Volume Descriptor Pointers and their tag checksums.
3. Follows the anchor's main Volume Descriptor Sequence (VDS), capped at 4 MiB and 2,048 descriptors.
4. Validates descriptor tag checksum, descriptor CRC, and recorded logical location.
5. Reports Primary Volume Descriptor identity, Partition Descriptor geometry, Logical Volume Descriptor identifiers, and bounded Type 1 partition maps.
6. Resolves and validates the File Set Descriptor (FSD) through its physical partition map, then reports the file-set identifier and root-directory ICB reference.
7. Validates the root directory File Entry / Extended File Entry and parses bounded short, long, and extended allocation descriptor records.
8. Reads recorded directory extents through supported Type 1 physical maps and parses File Identifier Descriptors (FID), validating tag CRC, logical location, record boundaries, and CS0 names.
9. Reads child File Entry / Extended File Entry metadata, including file type and information length.
10. Traverses child directories with an eight-level depth limit, a visited-ICB loop guard, and a 10,000-entry global budget.

This is **not** yet a complete UDF 2.50 filesystem reader. The single-file extraction endpoint supports only regular files with embedded data or recorded extents resolved through Type 1 physical partition maps. It rejects sparse, unrecorded, continuation, virtual, and metadata partition extents. It does not decrypt content or modify an image. PSARC support is limited to unencrypted zlib and uncompressed archives using the common 30-byte TOC and 16-bit block-size table; LZMA, encrypted, and alternate layouts are rejected. The PKG writer creates debug GameData patch packages intended for compatible CFW-oriented systems; it does not create retail NPDRM full-game packages and has not yet been validated on physical console hardware. FSD, ICB, and directory extent resolution currently support only 2048-byte logical blocks and Type 1 physical partition maps. Directory data is capped at 4 MiB, recursion at eight levels, and total FID records at 10,000. Non-recorded and continuation extents are not yet followed. Synthetic tests cover descriptor parsing, partition mapping, FSD/root ICB resolution, FID names, child file metadata, and loop protection. Compatibility with real PS3 retail images remains unverified until tested with lawful user-owned samples.

The parser accepts a seekable binary stream and reads only the sectors it needs; it does not load the entire ISO into memory. Extraction is capped at 32 MiB per file and validates every extent against both partition and image boundaries.

## Security before public hosting

The browser now has an experimental Type 1 UDF reader; this Python service remains the reference/fallback for layouts not yet supported locally. The API is not deployed yet. It now supports API-key authentication (`XP_API_KEY`), refuses production startup without a key, and applies a basic in-memory per-IP limit of 60 requests per minute. The Render blueprint generates a key and restricts CORS to the GitHub Pages origin. Before production use, add provider-side quotas, monitoring, request timeouts, and persistent/distributed rate limiting if scaling beyond one instance. CORS is not authentication. Never commit copyrighted disc images or proprietary game files.
