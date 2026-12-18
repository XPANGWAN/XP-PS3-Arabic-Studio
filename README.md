# XP-PS3-Arabic-Studio

A web-based workspace for inspecting PlayStation 3 game images and managing Arabic localization projects.

## Multi-game project model

The workspace is game-agnostic. Create a separate local project for each PS3 title, title ID, region, and revision. No game is hard-coded as the primary target. Project records are stored in the current browser using local storage; they are not synced between devices yet.

## First milestone

- Responsive dark interface for desktop and mobile.
- Workspace navigation for ISO analysis, translation, projects, and package building.
- Create and manage multiple independent game projects locally.
- Local ISO file selection and drag-and-drop.
- Basic file metadata inspection in the browser.
- Preliminary ISO 9660 descriptor signature check.
- Original ISO is never modified and file contents are not uploaded.

## Important technical status

This is the **foundation UI**, not a complete PS3 ISO extraction or conversion engine.

PS3 game discs commonly use UDF layouts (including UDF 2.50) and game-specific archives. The current browser check does not traverse UDF, decrypt archives, extract game assets, edit game text tables, rebuild disc images, or generate PKG files. Those require dedicated, tested format handlers and a server-side processing pipeline. The Package Builder is intentionally marked unavailable until those components are implemented and validated.

## Run locally

Open `index.html` in a modern browser, or serve the repository with any static web server.

## Planned milestones

1. UDF 2.50 reader and safe PS3 filesystem inspection.
2. PS3_GAME structure detection and game metadata report.
3. Game-specific archive adapters, starting with read-only PSARC inspection and bounded zlib/raw extraction into a ZIP manifest.
4. Translation import, placeholder validation, and Arabic shaping/RTL preview.
5. Per-game rebuild adapters with integrity checks.
6. PKG build pipeline for supported layouts only.

## Safety and file handling

- Work on copies; preserve original game images.
- Do not upload copyrighted game images to public repositories.
- Never distribute game images, proprietary game assets, or license material.
- A PKG output must only be offered when the selected game layout and lawful signing/licensing workflow are supported.

## External tooling compatibility review

A source-based review of candidate PS3 ISO, PSARC, archive, and package tools is maintained in [TOOL-COMPATIBILITY.md](TOOL-COMPATIBILITY.md). It distinguishes documented capabilities from features that still require real-game round-trip tests. No third-party tool is considered integrated or broadly supported based on documentation alone.

## Processing API milestone (in progress)

An optional FastAPI service now exists under `processor/`. It uses the external `extractps3iso` utility from [bucanero/ps3iso-utils](https://github.com/bucanero/ps3iso-utils) to extract a user-submitted ISO into a temporary job directory, then inspects the resulting `PS3_GAME/PARAM.SFO` and returns a bounded file manifest. It includes PARAM.SFO parser unit tests and a GitHub Actions check.

The API is **not deployed by this repository**. The static browser UI now includes a configurable PSARC workspace: enter the base URL of a separately deployed FastAPI processor to inspect archives, extract ZIPs, and scan extracted resources. The browser does not contain a hard-coded or hosted processor URL. Deploy the service only on a trusted host with adequate temporary storage, authentication, quotas, and abuse protection. `XP_ALLOWED_ORIGINS` configures browser CORS; use an explicit origin allowlist in production. GitHub Pages itself cannot run FastAPI.

See [processor setup and API documentation](processor/README.md).


### Archive support roadmap

PSARC support is implemented as a limited, read-only processor path: `/api/v1/inspect-psarc` indexes supported zlib archives and `/api/v1/extract-psarc` exports supported zlib/raw entries into a ZIP while preserving source file-ID order in a manifest. LZMA, encrypted archives, unverified variants, and repacking remain unsupported. The extraction helper currently has synthetic unit coverage only; real retail PS3 archives from multiple titles are still required before broad compatibility can be claimed. PSARC container support does not imply that every embedded game resource can be translated.


### PSARC inspector milestone (in progress)

The optional processor now includes a read-only PSARC v1.4 TOC and manifest inspector for zlib archives. It returns a bounded file index and rejects encrypted/LZMA variants for now. It does not extract game payloads, edit archives, or rebuild them. See [processor API documentation](processor/README.md).
