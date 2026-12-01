# Runtime Artifact Specification v1

Each strict manifest pins runtime name/version, full upstream commit, source URL, artifact origin,
platform/architecture/backend requirements, archive format/size/SHA-256, executable path and
SHA-256, dependencies, license, validation status and release channel. Unknown fields fail schema
validation.

The Phase 3 catalog contains `llamacpp-a300a9c-linux-x86_64-cpu-local`:

- source commit: `a300a9c33462f23d9d61e951650d249486f2b0f6`;
- archive size: `8,729,109` bytes;
- archive SHA-256: `9da442dba8d059824a1edc157b7ae7f71e75c37ee183ffa0312f977acfddb723`;
- executable SHA-256: `3a7ed1635fdec807020093daccbf02f1d0c6d5d9218fa9f23e3289c1facf3b7f`;
- backend: Linux x86_64 CPU;
- license: MIT.

This is a locally built archive from the pinned official source checkout. Its checksum proves that
the tested bytes match the manifest; it does **not** prove upstream binary authenticity. There is
therefore no `download_url` in the catalog and Adaptive will not invent one. A future network
artifact must have a separately reviewed HTTPS URL and checksum provenance.

Network download support requires explicit approval, HTTPS, no redirects, bounded timeouts and
size, sufficient free space, partial-file cleanup, exact size and SHA-256 verification. Extraction
rejects traversal, absolute paths, unsafe links, excessive expansion and unsafe executable paths.
No archive scripts are executed.
