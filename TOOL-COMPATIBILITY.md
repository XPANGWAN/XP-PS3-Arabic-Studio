# External Tool Compatibility Review

Status: documentation review only. No third-party binary has yet been executed against a real game image by this repository's CI.

This document records candidate components for the game-agnostic processing engine. A tool is not considered integrated or supported until its exact version, license, input/output behavior, and round-trip tests are verified.

## Compatibility matrix

| Component | Verified from upstream documentation | Candidate role | Important limits / open checks |
|---|---|---|---|
| [bucanero/ps3iso-utils](https://github.com/bucanero/ps3iso-utils) | Provides extractps3iso, makeps3iso, patchps3iso, and splitps3iso; documents Windows, Linux, macOS, and Docker builds. | ISO-to-folder extraction and folder-to-ISO rebuilding through a subprocess adapter. | Does not decode game-specific archives or translate resources. Confirm exact input encryption/dump prerequisites, tool version, exit codes, output validation, and license obligations before redistributing binaries. |
| [MilchRatchet/PSArcInterface](https://github.com/MilchRatchet/PSArcInterface) | C++20 library and CLI with pack/unpack modes; upstream lists tested Ratchet & Clank archives. Repository exposes a Zlib license. | First candidate for a PSARC adapter where compatibility is confirmed. | Upstream-confirmed game coverage is narrow; some listed titles were unpack-only. API is described as unstable. Must test pack/unpack round trips and preserve archive metadata before enabling writes. |
| [maxton/GameArchives](https://github.com/maxton/GameArchives) | C# archive-reading library; PSARC support is documented. Repository uses LGPL-3.0. | Optional read-only archive inspection adapter for formats it actually supports. | PSARC compressed entries currently document zlib support only; not a general PS3 archive solution. No write/repack capability is assumed. |
| [primetime43/PkgLens](https://github.com/primetime43/PkgLens) | Cross-platform CLI/desktop project covering PS3/PSP/Vita package inspection, extraction, editing/building, SELF/EBOOT, EDAT/SDAT, PSARC and disc-export tools. Repository uses GPL-3.0. | Separate package-processing adapter after legal and technical review. | GPL-3.0 has distribution implications. Upstream explicitly says rebuilt packages/unsigned executables target compatible patched loaders or emulators and do not guarantee stock retail/DEX bootability. Licensed content may require a RAP or content-specific key. |
| [PS3 Developer Wiki — PSARC](https://www.psdevwiki.com/ps3/index.php?title=PlayStation_archive_(PSARC)) | Documents PSARC manifest paths, archive flags, and zlib/LZMA compression. | Format reference for validation and test-case design. | Documentation is not an implementation and does not establish support for every game-specific PSARC variant. |

## Architecture decision

Use a game-agnostic orchestration layer with isolated adapters:

1. Disc adapter: validate the input, invoke a pinned ISO utility, and verify the extracted PS3_GAME layout and metadata.
2. Filesystem inspector: inventory files by signature and metadata, not extension alone. Keep extension-based labels as hints only.
3. Archive adapters: identify formats by magic/header and structural validation; never assume every .arc, .pak, .dat, or .bin shares one format.
4. Resource adapters: decode only explicitly supported resource formats; expose stable IDs and preserve unknown/binary data unchanged.
5. Translation layer: export/import neutral translation records, validate placeholders and encoding, and track source hashes.
6. Repack adapter: rebuild only the archive format whose packer has passed round-trip tests.
7. Disc/package stage: rebuild and verify only when the selected layout and signing/licensing path are documented and tested.

## Blocking gaps before claiming broad PS3 support

- A real UDF 2.50-capable PS3 disc filesystem reader/validation path is not yet established by this review.
- No universal game-resource format exists; archive and text formats vary by title and engine.
- No PSARC packer has yet been tested inside this repository's CI against representative real archives.
- XML/JSON support currently applies to standalone files only; it does not discover those files inside proprietary archives automatically.
- Arabic font glyph coverage, shaping, right-to-left layout, and in-game rendering must be tested separately from text replacement.
- A successful ISO rebuild is not proof that the game boots or that translated resources are loaded.
- PKG creation/signing must remain unavailable until a lawful, technically verified workflow is implemented.

## Acceptance gates

A format adapter may be marked supported only after all of the following pass:

- Positive and negative sample fixtures, including malformed/truncated inputs.
- Extract → repack → extract round trip with content hashes for unchanged entries.
- Exact path, case, ordering, compression, and metadata checks where required by the format.
- Translation replacement tests for UTF-8/UTF-16 and Arabic text, including placeholder preservation.
- No modification of the original source image/archive.
- CI test coverage for the adapter and clear reporting of unsupported variants.

## Source links

- https://github.com/bucanero/ps3iso-utils
- https://github.com/MilchRatchet/PSArcInterface
- https://github.com/maxton/GameArchives
- https://github.com/primetime43/PkgLens
- https://www.psdevwiki.com/ps3/index.php?title=PlayStation_archive_(PSARC)
