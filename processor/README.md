# XP PS3 Arabic Studio — Processing API

This is an optional server-side processing service. The static website does not upload an ISO automatically; a future explicit user action will be required before any image is sent to a processor.

## What it does

- Accepts one user-selected `.iso` upload over HTTP.
- Writes it to a unique temporary job directory (never to the repository).
- Calls the external `extractps3iso` utility from the PS3 ISO Utilities project.
- Looks for the extracted `PS3_GAME/PARAM.SFO` layout.
- Reads common PARAM.SFO string/integer fields and returns a bounded file manifest.
- Provides a read-only ISO 9660/UDF signature probe (`inspect_disc_descriptors`) for diagnostics and unit tests; this does not mount or traverse either filesystem.
- Parses IRD v6-v9 metadata, validates the trailing CRC32, and can map file-sector keys through the embedded ISO header for file-level verification.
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
- `POST /api/v1/inspect-psarc` — multipart field `file`, containing a `.psarc` archive (maximum 8 GiB). Reads the PSARC v1.4 30-byte TOC layout, decompresses the zlib manifest, checks path digests and safe paths, and returns a bounded file index. This is read-only; LZMA and encrypted archives are explicitly rejected.
- `POST /api/v1/extract-psarc` — multipart field `file`, containing a `.psarc` archive (maximum 8 GiB). Returns a downloadable ZIP with extracted supported zlib/raw entries and an extraction manifest that preserves source file-ID order. Per-file expansion is capped at 512 MiB and aggregate expansion at 8 GiB. This does not rebuild or modify the original PSARC.
- The `psarc_extract.py` module implements the extraction used by the endpoint. It preserves source file-ID order, writes `xp-psarc-extraction-manifest.json`, enforces 512 MiB per file and 8 GiB total expanded data, and refuses archives whose index exceeds the 5,000-row report cap. It does not repack PSARC.
- `POST /api/v1/inspect-ird` — multipart field `file`, containing an `.ird` file (maximum 2 MiB). Parses versions 6–9, validates structure and CRC32, and reports region/file hash counts.
- `POST /api/v1/verify-ird-jb-zip` — multipart fields `ird_file` (`.ird`, maximum 2 MiB) and `game_zip` (ZIP of a decrypted JB game folder, maximum 8 GiB). Resolves sector offsets through the IRD embedded ISO header, then compares each expected file's MD5. Reports OK, invalid, missing, and extra files. ZIP paths are checked and archive contents are streamed without extracting them to disk; expanded archive data is capped at 60 GiB.
- `POST /api/v1/inspect-ps3-iso` — multipart form field named `file`, containing a `.iso`.
- `POST /api/v1/inspect-resource` — multipart form field named `file`, containing a standalone `.xml` or `.json` resource. XML returns text nodes with element paths; JSON returns string leaves with RFC 6901 pointers. Both are read-only; the default maximum size is 5 MiB and each format has a 20,000-entry limit.
- `POST /api/v1/apply-json-translations` — multipart fields `file` (source `.json`) and `translations` (JSON object mapping JSON Pointers to translated strings). Returns the translated JSON structure; unknown pointers and non-string replacements are rejected.

Interactive API docs are available at `/docs` when the service is running.

## Important limitations and security

- This service is not deployed by the static GitHub repository. It must be installed on a trusted server with adequate disk space.
- Bind to localhost or place it behind an authenticated reverse proxy with TLS and upload/rate limits. **Do not expose this endpoint publicly as-is**: authentication, quotas, and abuse protection must be added before public hosting.
- PS3 disc images may be encrypted or incomplete. Extraction can fail without the correct lawful dump/decryption prerequisites. The service does not bypass encryption or obtain keys.
- IRD JB-folder verification uses the embedded ISO header to map sector offsets to file paths and compares file MD5 values. It validates decrypted JB-folder ZIPs only; it does not decrypt or validate encrypted ISO sectors, and special generated files such as LIC.DAT may need separate handling.
- The ISO descriptor probe only recognizes selected signatures and an anchor tag header; it does not validate a complete UDF 2.50 filesystem, multi-extent files, PS3 region tables, or payload decryption.
- Successful extraction identifies the disc game folder and common metadata. Asset discovery is extension-based. The resource inspector handles only standalone well-formed XML and JSON. XML rejects DTD/entity declarations; JSON rejects duplicate keys and non-standard numeric constants. Both extract strings without modifying the source. JSON translation application changes only existing string values selected by valid JSON Pointers; the response preserves the data structure and non-translated values, while normalizing output formatting. It does not decode proprietary game archives or binary formats, translate resources automatically, rebuild a game, sign content, or create a PKG.
- No ISO, extracted game data, license file, or other game asset is committed to Git.


### IRD JB-folder verification tests

The processor test suite includes synthetic ISO9660 directory records embedded in IRD fixtures and checks:
- successful file-level MD5 matching by the IRD sector key;
- detection of changed and missing files, plus extra ZIP entries;
- wrapper-folder handling independent of path case;
- ZIP path traversal rejection;
- IRD v6-v9 structure and CRC32 checks.

These deterministic unit tests cover ISO9660 and Joliet path decoding, multi-extent file mapping, wrapper-folder case handling, and ZIP safety. They are not substitutes for validation against user-supplied real IRD/game dumps.


### PSARC inspector test coverage

Synthetic PSARC fixtures verify v1.4 header/TOC parsing, zlib manifest decoding, file-path digest matching, bounded file indexing, unsafe manifest-path rejection, and explicit rejection of LZMA/encrypted archives. These tests do not establish compatibility with every retail PSARC variant or validate file payloads beyond the manifest/index.


### PSARC extraction helper tests

The processor now has a bounded ZIP-extraction helper for the already validated zlib/raw PSARC subset. Synthetic tests check payload extraction, source file-ID order metadata, the per-file expansion limit, mixed raw/zlib multi-block decoding, empty entries, corrupt compressed data, and block-table bounds. The helper is exposed through `POST /api/v1/extract-psarc` and has not been tested against a real retail PS3 archive. LZMA/encrypted variants and PSARC rebuilding remain unsupported.


## Browser integration and CORS

The static GitHub Pages UI can connect to a separately deployed processor by entering its base URL in the PSARC workspace. The browser calls `/api/v1/inspect-psarc` and `/api/v1/extract-psarc` directly; no processor URL is bundled into the site. The processor enables CORS using `XP_ALLOWED_ORIGINS`, a comma-separated list of allowed browser origins. The default `*` is convenient for local testing but production deployments should set this variable to the exact GitHub Pages origin (for example, `https://xpangwan.github.io`). CORS is not authentication or upload protection; deploy the processor behind suitable access controls and resource limits.


### Extracted ZIP resource scanner

`POST /api/v1/scan-psarc-zip` accepts a ZIP produced by the PSARC extraction flow and returns a bounded resource inventory. It classifies known text, font, image, audio, archive, and unknown extensions. It parses text only from strict UTF-8 XML, JSON, TXT, and CSV files (up to 5 MiB each); it does not decode proprietary game formats or binary resources. ZIP path traversal, case-insensitive and Unicode-normalized duplicate paths, file/directory collisions, symlinks, encrypted entries, oversized entries, and excessive expanded data are rejected. XML/JSON traversal is iterative and bounded; malformed text files are reported individually without aborting the scan. The report distinguishes the actual number of discovered strings from rows omitted by output limits. Synthetic tests cover categories, supported text extraction, path traversal, normalized duplicates, file/directory collisions, malformed XML, normal directory entries, and non-UTF-8 data.
