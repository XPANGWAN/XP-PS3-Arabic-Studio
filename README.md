# XP-PS3-Arabic-Studio

A web-based workspace for inspecting PlayStation 3 game images and managing Arabic localization projects.

## First milestone

- Responsive dark interface for desktop and mobile.
- Workspace navigation for ISO analysis, translation, projects, and package building.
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
3. Game-specific archive adapters and extraction manifests.
4. Translation import, placeholder validation, and Arabic shaping/RTL preview.
5. Per-game rebuild adapters with integrity checks.
6. PKG build pipeline for supported layouts only.

## Safety and file handling

- Work on copies; preserve original game images.
- Do not upload copyrighted game images to public repositories.
- Never distribute game images, proprietary game assets, or license material.
- A PKG output must only be offered when the selected game layout and lawful signing/licensing workflow are supported.
