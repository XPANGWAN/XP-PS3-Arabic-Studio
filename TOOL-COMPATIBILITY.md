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

## PS3 disc filesystem findings (second review)

PS3 disc handling should not be reduced to the statement 'PS3 uses UDF'. The reviewed examples show that some PS3 images are hybrid: ISO 9660 descriptors begin at sector 16 and UDF 2.50 descriptors at sector 256, with both trees describing the same files. A documented Tales of Xillia image also contains a file larger than 2 GiB represented by multiple consecutive ISO 9660 directory records; a correct reader must merge multi-extent records rather than treating each extent as a separate file.

PS3 Blu-ray images also carry a sector-region table. The filesystem structure can be readable while some file data sectors are encrypted; decrypted dumps may retain a region table that still labels regions as encrypted. Therefore, region-table flags alone must not be treated as proof that a file is ciphertext, and a readable directory tree must not be treated as proof that every file payload is usable.

### Additional candidates and references

| Component | What upstream documents | Decision |
|---|---|---|
| [VideoGameFileSystemParser](https://github.com/purelogiccode/VideoGameFileSystemParser) | MIT-licensed .NET parser library; its platform table lists PS3 with UDF first and ISO 9660 fallback. | Interesting UDF research candidate, but very small project footprint and no PS3 real-image validation found in this review. Do not make it a production dependency until independently tested. |
| [libudfread](https://code.videolan.org/videolan/libudfread) | LGPL-2.0-or-later UDF reader maintained by VideoLAN; package documentation says it reads UDF filesystems from devices and image files. | Mature generic UDF reader candidate for a small native helper. The reviewed package page does not prove PS3 UDF 2.50 profile compatibility or PS3 hybrid-disc edge-case coverage; test before adoption. |
| [FlexBy420/pyird](https://github.com/FlexBy420/pyird) | MIT-licensed validator for PS3 JB folders and decrypted ISO backups against IRD metadata, with file-level integrity verification. | Strong candidate for post-extraction integrity validation when a matching IRD exists. It is not a filesystem extractor and does not decrypt an ISO. |
| [infinitykkj/PS3-PKG-Module extract_iso.py](https://github.com/infinitykkj/PS3-PKG-Module/blob/main/extract_iso.py) | Python ISO 9660 reader/extractor supporting Joliet and selective extraction; its own header says ISO inputs are assumed decrypted. | Useful source for understanding a lightweight ISO 9660 implementation, but not a UDF implementation and not a substitute for the existing PS3-aware extractor without extensive review. |
| [vs-sr-dev/ps3-talesofxillia-doc](https://github.com/vs-sr-dev/ps3-talesofxillia-doc/blob/main/docs/02-the-disc.md) | Detailed measured example of a PS3 hybrid ISO, region table, and ISO 9660 multi-extent file. | Valuable real-image technical reference and fixture-design guide; not a general-purpose library. |

### Revised filesystem strategy

1. Keep bucanero/ps3iso-utils as the first extraction/rebuild candidate because it is specifically built around PS3 ISO workflows and already backs the current processor endpoint.
2. Do not write a second custom UDF reader yet. First test the existing extractor on legally obtained, known-good decrypted images from more than one title and record exact tool version, exit code, output tree, PARAM.SFO metadata, file counts, and byte totals.
3. Add independent validation using IRD where a matching IRD is available; report 'not verified' when no matching IRD exists rather than treating extraction success as integrity proof.
4. Keep a separate read-only filesystem probe as a future diagnostic adapter. Evaluate libudfread and VideoGameFileSystemParser against the same fixtures before selecting one.
5. Test ISO 9660 multi-extent handling explicitly, including a synthetic fixture with multiple extents and a large-file size, even if the production extractor normally hides that detail.
6. Preserve original ISO bytes and never attempt to decrypt, patch, or rewrite sectors as part of the read-only inspection path.

### Current repository implementation gaps found during code review

- The current API delegates disc parsing to extractps3iso; it does not independently inspect the ISO 9660/UDF descriptors or PS3 region table.
- The current inventory classifies resources by filename extension only. It does not identify binary formats by magic signatures.
- The ISO inspection endpoint deletes its temporary extracted tree after returning the report. This is appropriate for a disposable inspection endpoint, but a later translation workflow will need an explicit, authenticated job workspace with quotas, retention limits, and cleanup; it cannot assume the extracted files remain available.
- A successful extractor exit plus PS3_GAME/PARAM.SFO discovery is only an extraction/layout check, not an IRD integrity check and not proof that the game boots.

## Additional source links

- https://github.com/purelogiccode/VideoGameFileSystemParser
- https://code.videolan.org/videolan/libudfread
- https://github.com/FlexBy420/pyird
- https://github.com/infinitykkj/PS3-PKG-Module/blob/main/extract_iso.py
- https://github.com/vs-sr-dev/ps3-talesofxillia-doc/blob/main/docs/02-the-disc.md

## IRD verification research (third review)

The PS3 Developer Wiki describes IRD v6-v9 as metadata plus compressed header/footer data, region hashes, per-file MD5 hashes keyed by sector offsets, PIC data, and a trailing CRC. IRD is used to verify the files inside a dump; it is not equivalent to hashing the whole ISO. The metadata prefix includes TITLE_ID, TITLE, PS3_SYSTEM_VER, VERSION, and APP_VER.

A relevant existing implementation candidate is [FlexBy420/pyird](https://github.com/FlexBy420/pyird), which is MIT-licensed and documents validation of JB folders and decrypted ISO backups by comparing file-level MD5 values against IRD entries. It also supports local/online IRD lookup. Its documented app is a desktop GUI; a reusable CLI/API contract has not yet been established, so this project must not pretend it can invoke it as a backend library.

The processor now exposes a deliberately limited IRD metadata-prefix inspector for v6-v9. It is useful for identity matching and rejecting malformed headers only. It is NOT an IRD integrity validator: it does not parse or verify the full hash table, CRC, encrypted region metadata, or compare game files. Full verification remains blocked until a tested parser and a reliable mapping from IRD sector keys to extracted file paths are integrated.

Sources:
- https://www.psdevwiki.com/ps3/index.php?title=IRD
- https://github.com/FlexBy420/pyird
- https://github.com/Zarh/ird_tools
- https://github.com/ifcaro/PS3-ISO-Rebuilder


## IRD-to-JB file verification implementation review

A further source-level review of [FlexBy420/pyird](https://github.com/FlexBy420/pyird) confirmed the practical mapping strategy: parse the gzip-compressed ISO header embedded in the IRD, map each IRD sector key to the ISO directory entry's first extent, normalize the relative path, then compare the file payload MD5. Its validator supports both extracted JB folders and decrypted ISO files. The XP processor implements a bounded ZIP/JB-folder variant of this workflow; it does not vendor pyird modules or claim encrypted-ISO validation. pyird is MIT-licensed; its license was reviewed as part of compatibility research.

Relevant upstream implementation areas reviewed:
- `core/ird.py`: IRD record parsing, embedded header/footer, sector keys, CRC32.
- `core/iso.py`: ISO9660/Joliet embedded-header traversal and first extents.
- `core/validator.py`: sector-key-to-path mapping and file-level MD5 comparison.
- `utils/gzip.py`: embedded gzip payload handling.

This review is an implementation reference, not a claim that every PS3 filesystem variation is supported. ISO9660/Joliet parsing, multi-extent handling, generated license-file exceptions, and real-world IRD compatibility still require validation against real game dumps.


## PSARC archive support review (fourth review)

PSARC is a real multi-game PS3 archive format, but archive-container support must be separated from support for the files stored inside it. The PS3 Developer Wiki documents PSARC listing and extraction tools and warns that rebuilding should preserve original file IDs/order; deleting or reordering entries can displace IDs. This matters for safe translation/repacking workflows.

Candidates reviewed:
- **AlexAltea/psarc-tool**: open-source C/C++ command-line port of the Open PSARC PS3 extractor. Documented operations include listing entries and extracting all or selected file-ID ranges. A source/build and compression-variant audit is still required before choosing it as a backend.
- **MilchRatchet/PSArcInterface**: C++20 library/CLI with pack and unpack modes. Its README names tested Ratchet & Clank PS3 titles, but says the API is unstable and the test coverage is limited to unpacking for some titles.
- **maxton/GameArchives**: C# multi-format reader supporting PSARC with zlib and lzma mentioned in the format overview, but its README says only zlib-compressed PSARC archives are currently supported; LGPL-3.0.
- **ShadelessFox/psarc**: viewer/CLI with list and extract commands; GPL-3.0, so adopting or embedding it would impose licensing considerations.
- **UnPSARC**: MIT-licensed extractor/repacker; README says PS3 compatibility for Uncharted and The Last of Us is untested and some archives require Oodle support.
- **PkgLens**: modern PS3 toolkit including PSARC inspection/extraction, but a .NET-based desktop/CLI project; deployment and command-line integration would need a separate audit.

Decision: do not select a single PSARC implementation as a universal PS3 solution yet. First build a small compatibility corpus covering zlib, LZMA, Oodle/other compression flags, encrypted game-specific variants, and preservation of archive entry IDs/order. Initial integration should be read-only listing/extraction with per-entry limits and path validation; repacking must remain disabled until round-trip tests prove byte/layout expectations for each supported variant.


## PSARC inspector implementation status (fifth review)

The processor now has a read-only `/api/v1/inspect-psarc` endpoint. It parses the PSARC v1.4 32-byte header and 30-byte TOC entries, reads the 16-bit block-size table, decodes the first manifest entry using zlib blocks, checks per-file path MD5 digests, validates relative manifest paths, and returns a bounded index. It accepts zlib-compressed or raw blocks for the manifest. It explicitly rejects encrypted archives, LZMA archives, unknown flags, unsupported TOC layouts, malformed manifests, and unsafe/duplicate paths. No game payloads are extracted or modified and no archive rebuild is implemented. Synthetic unit tests are not a substitute for real PS3 archive fixtures.

Format references: [PS3 Developer Wiki](https://www.psdevwiki.com/ps3/PlayStation_archive_%28PSARC%29), [RocksmithToolkit PSARC reader](https://github.com/rscustom/rocksmith-custom-song-toolkit/blob/master/RocksmithToolkitLib/PSARC/PSARC.cs), and [libPSARC format notes](https://github-wiki-see.page/m/GaticusHax/libPSARC/wiki/Documentation-libPSARC-PSARC-File-Format).
