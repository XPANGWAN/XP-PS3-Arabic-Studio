# XP PS3 Arabic Studio — Processing API

This is an optional server-side processing service. The static website does not upload an ISO automatically; a future explicit user action will be required before any image is sent to a processor.

## What it does

- Accepts one user-selected `.iso` upload over HTTP.
- Writes it to a unique temporary job directory (never to the repository).
- Calls the external `extractps3iso` utility from the PS3 ISO Utilities project.
- Looks for the extracted `PS3_GAME/PARAM.SFO` layout.
- Reads common PARAM.SFO string/integer fields and returns a bounded file manifest.
- Provides a read-only ISO 9660/UDF signature probe (`inspect_disc_descriptors`) for diagnostics and unit tests; this does not mount or traverse either filesystem.
- Parses the IRD v6-v9 structure, counts region/file hash records, and validates the trailing CRC32; it does not compare those hashes with a game dump.
- Inspects standalone XML and JSON resources and extracts bounded text nodes/strings with stable element paths or RFC 6901 JSON Pointers for translation workflows.
- Applies reviewed JSON translations by pointer while preserving all other values and the original JSON data structure.
- Deletes the complete temporary job directory after the response, including on errors.

## Requirements

- Python 3.11+
- `extractps3iso` from [bucanero/ps3iso-utils](https://github.com/bucanero/ps3iso-utils), installed and available on PATH.
- Sufficient temporary disk space for the uploaded image and extracted game. The default upload limit is 200 GiB; configure it for the host.

Install and run:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8787
```

Set `EXTRACTPS3ISO_BIN`, `MAX_UPLOAD_BYTES`, `MAX_FILES_IN_REPORT`, `MAX_ASSET_SAMPLES`, `MAX_TEXT_RESOURCE_BYTES`, `MAX_XML_TEXT_ENTRIES`, `MAX_JSON_TEXT_ENTRIES`, `EXTRACT_TIMEOUT_SECONDS`, and `XP_WORK_ROOT` as needed.

## API

- `GET /health` — service and extractor availability.
- `POST /api/v1/probe-ps3-iso` — reads at most the first 257 × 2048-byte sectors of a `.iso` and reports selected ISO 9660/UDF signatures. This is a diagnostic signature probe, not a filesystem mount, full UDF 2.50 validator, encryption detector, or extractor.
- `POST /api/v1/inspect-ird` — multipart field `file`, containing an `.ird` file (maximum 2 MiB). Parses versions 6–9, validates structure and CRC32, and reports region/file hash counts; it does not compare hashes with a game dump.
- `POST /api/v1/inspect-ps3-iso` — multipart form field named `file`, containing a `.iso`.
- `POST /api/v1/inspect-resource` — multipart form field named `file`, containing a standalone `.xml` or `.json` resource. XML returns text nodes with element paths; JSON returns string leaves with RFC 6901 pointers. Both are read-only; the default maximum size is 5 MiB and each format has a 20,000-entry limit.
- `POST /api/v1/apply-json-translations` — multipart fields `file` (source `.json`) and `translations` (JSON object mapping JSON Pointers to translated strings). Returns the translated JSON structure; unknown pointers and non-string replacements are rejected.

Interactive API docs are available at `/docs` when the service is running.

## Important limitations and security

- This service is not deployed by the static GitHub repository. It must be installed on a trusted server with adequate disk space.
- Bind to localhost or place it behind an authenticated reverse proxy with TLS and upload/rate limits. **Do not expose this endpoint publicly as-is**: authentication, quotas, and abuse protection must be added before public hosting.
- PS3 disc images may be encrypted or incomplete. Extraction can fail without the correct lawful dump/decryption prerequisites. The service does not bypass encryption or obtain keys.
- IRD inspection validates structure, region/file hash record lengths, and trailing CRC32. It still does not compare file hashes against extracted game files, because the IRD sector-offset-to-path mapping is not implemented.
- The ISO descriptor probe only recognizes selected signatures and an anchor tag header; it does not validate a complete UDF 2.50 filesystem, multi-extent files, PS3 region tables, or payload decryption.
- Successful extraction identifies the disc game folder and common metadata. Asset discovery is extension-based. The resource inspector handles only standalone well-formed XML and JSON. XML rejects DTD/entity declarations; JSON rejects duplicate keys and non-standard numeric constants. Both extract strings without modifying the source. JSON translation application changes only existing string values selected by valid JSON Pointers; the response preserves the data structure and non-translated values, while normalizing output formatting. It does not decode proprietary game archives or binary formats, translate resources automatically, rebuild a game, sign content, or create a PKG.
- No ISO, extracted game data, license file, or other game asset is committed to Git.
