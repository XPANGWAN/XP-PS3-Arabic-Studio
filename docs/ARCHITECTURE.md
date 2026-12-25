# Architecture

## Layers

- `src/`: React web interface and local project workflow.
- `backend/app/`: FastAPI service, bounded UDF extraction, common PSARC extraction/rebuild, and restricted debug GameData patch-PKG writer.
- Future `engines/`: isolated format adapters (ISO/UDF, SFO, PSARC, text resources, fonts).
- `backend/tests/`: API contract tests.
- `.github/workflows/`: frontend build and backend test automation.

## Project data

The first milestone stores projects in browser localStorage. This is device-local and not synchronized. A future authenticated backend and database migration must be designed before multi-device or collaborative storage is promised.

## Processing contract

The frontend must not infer that a format is supported from its filename extension. A backend capability is considered ready only when an implemented adapter and its tests demonstrate the advertised operation. Long-running file operations use bounded uploads and thread-pool execution; production hosting still needs queued jobs, progress reporting, cancellation, cleanup, authentication and quotas.

## Safety

Keep originals immutable. Use per-job temporary directories, size limits, archive path traversal protection, explicit CORS origins, authentication, quotas and retention rules before public deployment.
