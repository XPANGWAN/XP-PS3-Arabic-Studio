# Architecture

## Layers

- `src/`: React web interface, local project workflow, and browser-side format engines.
- `src/engines/`: TypeScript implementations that run inside the user's browser without a server.
- `backend/app/`: retained Python reference implementation and optional API service during the migration; it is not executed by GitHub Pages.
- Future `engines/`: isolated format adapters (ISO/UDF, SFO, PSARC, text resources, fonts).
- `backend/tests/`: API contract tests.
- `.github/workflows/`: frontend build and backend test automation.

## GitHub-only processing migration

The target deployment is static GitHub Pages plus browser-side processing. GitHub Actions builds and tests the static app; Actions runners are temporary CI workers and must not be treated as a permanent API server. Format engines are migrated incrementally and independently. PARAM.SFO is implemented in `src/engines/sfo.ts` with bounded, read-only parsing. Common PSARC inspection, extraction, and zlib rebuild are implemented in `src/engines/psarc.ts`, including manifest MD5 validation, path traversal checks, size bounds, and round-trip extraction checks. A bounded ISO-9660 directory reader and single-file extractor are now implemented in `src/engines/iso9660.ts`; it rejects interleaved and multi-extent files and caps extracted files at 32 MiB. An experimental browser-side UDF Type 1 inspector/extractor is now implemented in `src/engines/udf.ts`, with tag checksum/CRC/location checks, Anchor/VDS/FSD resolution, Type 1 partition mapping, bounded FID traversal, loop/depth/entry limits, and 32 MiB extraction. The Python implementation remains the parity reference and optional fallback; browser UDF compatibility is not yet established against a shared fixture suite. The restricted debug GameData PKG writer has now been ported to `src/engines/pkg.ts`, including SHA-1 counter-stream handling and the existing bounded path/file rules. Its compatibility still needs fixture comparison against the Python reference before generated packages can be treated as validated. The Python implementations remain intact as parity references until each browser engine has matching fixtures and regression coverage. Do not advertise a migrated capability as ready before its CI build succeeds and real/synthetic format fixtures validate the browser behavior.

## Disc-to-project workflow

When an ISO is inspected, the frontend looks for `PS3_GAME/PARAM.SFO`, parses its title and Title ID locally, and creates a project or reopens the existing matching project. The disc inspector can batch-extract supported text resources into that project's local workspace with strict per-file and aggregate size limits. ISO extraction indexes the image once per batch; the experimental UDF fallback is deliberately more limited. This workflow does not modify the disc image or claim that every game resource is translatable.

## Project data

The first milestone stores projects in browser localStorage. This is device-local and not synchronized. A future authenticated backend and database migration must be designed before multi-device or collaborative storage is promised.

## Processing contract

The frontend must not infer that a format is supported from its filename extension. A backend capability is considered ready only when an implemented adapter and its tests demonstrate the advertised operation. Long-running file operations use bounded uploads and thread-pool execution; production hosting still needs queued jobs, progress reporting, cancellation, cleanup, authentication and quotas.

## Safety

Keep originals immutable. Use per-job temporary directories, size limits, archive path traversal protection, explicit CORS origins, authentication, quotas and retention rules before public deployment.
