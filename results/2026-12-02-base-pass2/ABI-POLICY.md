# Policy proposal for GNU ld to LLD version metadata changes

**Decision requested from the user and HQ**. Allow linker-generated `SHN_ABS` and version-parent differences across Base when the per-library ABI gate passes. Retain those differences in the release record.

| Difference | Proposed gate |
| --- | --- |
| 1. Defined function/data symbols and symbol versions | Require the same names, bindings, types, visibility, and default/nondefault `@`/`@@` assignments. Require the same public version node names and SONAME. Review any intentional public API change separately. |
| 2. Synthetic ABS symbols named after version nodes | Accept linker-generated names after checking that they exactly match defined version node names and that no RPM consumer uses them as symbols. Keep real application-defined ABS symbols in the public ABI comparison. |
| 3. Parent records under `VERDEF` | Accept a parent-record-only delta with version names and per-export assignments intact. Keep the full `readelf -W -V` comparison in the release record. |
| 4. Other differences | Review type/layout/calling-convention differences from `abidiff`, dependency changes, SONAME or path changes, and debug-pair gaps individually. A clean dynamic symbol list alone is insufficient. |

## Evidence and limits

The probe links a two-node DSO from the same object and version map with GNU ld and the `151449` LLD **22.1.8**. GNU ld emits two synthetic ABS exports and one parent edge. LLD retains the two named versions and real versioned exports. GNU ld and LLD each successfully linked the consumer against either DSO. All **16/16** consumer, DSO and loader combinations ran successfully, including those on Tizen glibc **2.40**. The test checks normal relocations, `dlsym` of a real API and `dlvsym` of a specific version. [Probe script](scripts/version-policy-probe.sh) · [Probe output](evidence/version-policy-probe.txt)

Glibc validates version requirements by comparing the version name and hash in the definition record. It builds a version-index table from each definition’s leading name and resolves symbols using the version index/hash/name. These paths do not follow the parent auxiliary records for ordinary resolution. [Glibc `dl-version.c`](https://github.com/bminor/glibc/blob/glibc-2.40/elf/dl-version.c) · [Glibc `dl-lookup.c`](https://github.com/bminor/glibc/blob/glibc-2.40/elf/dl-lookup.c)

An explicit `dlsym(handle, "TEST_1")` is observably different. GNU ld’s synthetic ABS symbol is found at address zero with no loader error. For LLD the lookup reports the symbol absent. An explicit reference to a version-node name, a custom ELF parser, and existing ABI tooling that inspects parent records are outside the normal API resolution evidence. Scan source and undefined symbols for references to those specific synthetic names, and review tooling and downstream packages that consume the metadata before applying this exception to a release.

A static import scan checked the 148 observed armv7l version names in **2,677 armv7l** and **2,687 aarch64** linked objects from published `151449`. It found zero ordinary imports of those names across **5,364 objects**. This scan covers ELF imports. Runtime strings assembled or passed to `dlsym` still need separate consumer review. [Coverage](out/synthetic-import-coverage.csv) · [Scanned names](out/synthetic-version-names.txt)

## Release gate

Run `abidiff` with checksum-verified published and candidate binary RPMs and CRC-verified paired debug ELFs. Keep the raw exit status and report. Independently extract the public symbol tuple, version definitions, SONAME and `DT_NEEDED` with `readelf`. Approve only the specific `(2)` and `(3)` findings when `(1)` and `(4)` pass or have an independent signed-off exception. Require focused downstream load and link tests for critical ABI changes and record any missing comparison as pending. Rollout requires user/HQ approval.
