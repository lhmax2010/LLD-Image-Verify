# LLVM LLD image verification · QuickBuild 1243921

## Headline · The image build used GNU ld.bfd by default

Only **44 of 11,273 ELF instances (0.39%)** carry the expected Tizen LLD 22.1.8 marker. All 44 are in the `coreclr` and `coreclr-diagnostics` source RPMs, with 19 runtime and 3 diagnostics instances per headed architecture. At both exact source revisions, `eng/common/native/init-compiler.sh` lines 137–146 probe Clang with `-fuse-ld=lld` and export it through `LDFLAGS` after success. CMake independently identifies LLD 22.1.8 in the `coreclr` logs at ARMv7l L739 and AArch64 L734, and in the diagnostics logs at ARMv7l L16064 and AArch64 L16065. All 44 ELF markers come from CRC-matched debuginfo. [Runtime selector](evidence/coreclr/coreclr-eng_common_native_init-compiler.sh#L137) · [Diagnostics selector](evidence/coreclr/coreclr-diagnostics-eng_common_native_init-compiler.sh#L137) · [ARMv7l runtime log](evidence/coreclr/coreclr-armv7l.log#L739) · [AArch64 runtime log](evidence/coreclr/coreclr-aarch64.log#L734) · [ARMv7l diagnostics log](evidence/coreclr/coreclr-diagnostics-armv7l.log#L16064) · [AArch64 diagnostics log](evidence/coreclr/coreclr-diagnostics-aarch64.log#L16065)

Chromium contributes 29/11,273 instances with its annotated LLVM `LLD 22.0.0` marker. The RPi boot images have 126/126 ET_REL module instances with a matching `LD [M]` action from a build that exported `LLVM=1`, which selects Kbuild's LLD path. The running ARMv7l RPi kernel independently reports LLD 22.1.8. The Chromium marker and the Kbuild evidence are outside the 44-instance expected-marker count. [Chromium artifact evidence](out/exception-evidence-reviewed.csv) · [Per-module build lines](out/exception-evidence-reviewed.csv) · [Running kernel](board/runtime-core.txt) · [Kbuild LLVM selection](https://docs.kernel.org/kbuild/llvm.html#the-llvm-argument)

**Root cause.** QB 1243921 pinned Base `20261127.134540`. That snapshot's LLVM `22.1.8-1.7` was built from `61ef5d31ca91025c414c748477bef0c64ddfa67c` without `CLANG_DEFAULT_LINKER=lld`. The native ARMv7l and AArch64 driver probes and the accelerator probes all selected `ld`, which resolved to GNU ld.bfd. [Base build input](evidence/1243921/full-log.txt#L6604) · [Base LLVM RPMs](evidence/llvm-default/20261127.134540-rpm-evidence.json) · [Native probes](evidence/base-driver/) · [Accelerator probes](evidence/accelerator/)

**Impact.** The archived `20261120.082536` audit confirmed LLD-family evidence for **6,892/7,071 (97.5%)** Unified-sourced instances. The current Unified-sourced expected LLD 22.1.8 marker count is **44/6,789 (0.65%)**. For the narrower marker comparison, the old archived comments contain the same literal marker in **6,733/7,071 (95.22%)** Unified-sourced instances. The whole-image 0.39% uses all 11,273 current instances. The older LLD-family endpoint also counted non-marker proof such as kernel build evidence. [Earlier denominators](calibration/earlier-denominators.csv) · [Archived observations](calibration/earlier-evidence.csv.gz) · [Current inventory](out/combined/files.csv)

The supplied Unified download belongs to successful **QB 1243921**. Its published ID is `tizen-unified-toolchain_20261130.074219` and `build.xml` records Base `tizen-base-toolchain_20261127.134540`. QB 1243925 was a separate Base GC job for `20261130.081514`, and its status is failed. The audit covers the six ARM images under the supplied Unified release. [Unified QB](https://quickbuild.tizen.org/build/1243921) · [Captured Unified job](evidence/1243921/overview.txt) · [Base GC QB](https://quickbuild.tizen.org/build/1243925) · [Captured Base GC job](evidence/1243925/overview.txt) · [Published image directory](https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219/images/standard/) · [build.xml](evidence/new/build.xml)

## Toolchain selection

**This Base Clang defaults to GNU ld.bfd on ARMv7l and AArch64.** The native Clang and binutils packages came from the exact published Base repository and their RPM SHA256s were checked. Both reconstructed native build roots ran `<triple>-clang -### a.o -o a`. They chose `ld` with and without the installed `clang.cfg`. The extracted `ld` and `ld.bfd` have identical SHA256 on each architecture. The positive control `-fuse-ld=lld` chose `ld.lld` on both. AArch64 required rebasing a guest-absolute loader symlink within the temporary probe root. The probe did not change a package or published image. [ARMv7l commands](evidence/base-driver/armv7l-driver.txt) · [AArch64 commands](evidence/base-driver/aarch64-driver.txt) · [RPM identity and configuration](evidence/base-driver/)

The Unified package logs record `clang-accel-x86_64-*-0.4-1.2`. The two accelerator RPM headers give the same SHA256 for the host Clang member. The extracted host Clang matches that digest and independently selects `ld` for both target triples unless explicitly given `-fuse-ld=lld`. The accelerated probe exercises compiler resolution in a reconstructed search path. Individual real links and binaries remain subject to the flags and artifacts recorded for their own packages. [Accelerator receipts and probes](evidence/accelerator/) · [DBus ARMv7l log excerpt](evidence/targeted-logs/unified-armv7l-dbus.txt) · [DBus AArch64 log excerpt](evidence/targeted-logs/unified-aarch64-dbus.txt)

The native `clang.cfg` sets the target and resource directory. The complete Base LLVM build logs show no `-DCLANG_DEFAULT_LINKER=lld`. The RPM macro reads `%{?build_ldflags}` into `LDFLAGS` when unset. Rust macros invoke Rust's own compiler and use target-specific defaults unless explicitly overridden. Rust objects use their own linker evidence. [Base LLVM and package log receipts](evidence/targeted-logs/log-receipts.json) · [Native config and ld hashes](evidence/base-driver/armv7l-configs-and-paths.txt) · [Rust RPM macro evidence](evidence/rust/)

### Which LLVM revision the job consumed

[Gerrit change 362074](https://review.tizen.org/gerrit/c/platform/upstream/llvm/+/362074/2) is **MERGED** on `platform/upstream/llvm:tizen_base`. The original patch set 1 commit `2c661e1c3976c8108987e05049af5cafd665a18d` introduces the flag immediately above `61ef5d31…`. The merged patch set 2 commit is `f346dd75e87de324dc2abe61454ca1c49969d12d`, with parent `7b05a13744d1cf81a5e9cff22a27eb037bf1b6a8`. The merged recipe adds `-DCLANG_DEFAULT_LINKER=lld` for projects whose `_toolchain` is `clang`. [Gerrit status and branch](evidence/llvm-default/gerrit-362074.json) · [Original patch](evidence/llvm-default/llvm-362074-1-spec.diff) · [Merged spec diff](evidence/llvm-default/llvm-362074-2-spec.diff)

QB 1243921 used `Ref. Snapshot`, with Unified Profile `20261127.023012` and the explicit Base URL ending in `20261127.134540`, at log lines 6597–6605. The release `build.xml` records the same `base_id`. That Base manifest pins `platform/upstream/llvm` to `61ef5d31…`, and the released Clang and LLVM RPM headers carry that exact VCS revision. The Unified job resolved the fixed Base repository and its published binaries. A later merge into live `tizen_base` could only affect a Base artifact built from that merged revision. [QB variables](evidence/1243921/full-log.txt#L6597) · [Published build.xml](evidence/new/build.xml) · [Base manifest](evidence/llvm-default/base-20261127.134540-manifest.xml#L113) · [RPM VCS receipts](evidence/llvm-default/20261127.134540-rpm-evidence.json)

<!-- BASE-SERIES-BEGIN -->
## Base LLVM revision by snapshot

The table covers the 18 distinct downloadable Base snapshot IDs in the publication and RBS indexes within the requested interval, plus two retired snapshots from the archived RPM inventory. The Release is the published ARMv7l RPM release. An expected driver result is inferred from the exact spec and available ARMv7l CMake log. The four linked probe rows record actual driver output. [Publication index](evidence/base-series/snapshots-index.html) · [RBS index](evidence/base-series/RBS-index.html) · [Full revisions and package metadata](evidence/base-series/base-llvm-by-snapshot.csv)

| Base snapshot | ARMv7l LLVM VCS | RPM version-release | Spec passes LLD default | ARMv7l Clang default |
| --- | --- | --- | --- | --- |
| 20261119.042539 | [`f346dd75e87d`](evidence/base-series/llvm-f346dd75e87de324dc2abe61454ca1c49969d12d.spec) | 22.1.8-1.6 | [Yes](evidence/base-series/llvm-f346dd75e87de324dc2abe61454ca1c49969d12d.spec) | [ld.lld probed](evidence/base-series/archived-20261119-armv7l/clang-default.txt) |
| 20261120.145751 | [`f346dd75e87d`](evidence/base-series/llvm-f346dd75e87de324dc2abe61454ca1c49969d12d.spec) | 22.1.8-1.8 | [Yes](evidence/base-series/llvm-f346dd75e87de324dc2abe61454ca1c49969d12d.spec) | ld.lld expected |
| 20261125.131506 | [`83fc3e2a800a`](evidence/base-series/llvm-83fc3e2a800afcbf298ecf13e870a3a74dc546e9.spec) | 22.1.8-2.3 | [Yes](evidence/base-series/llvm-83fc3e2a800afcbf298ecf13e870a3a74dc546e9.spec), [log lld](evidence/base-series/20261125.131506-llvm-log.txt) | ld.lld expected |
| 20261125.131555 | [`96bcbbe63379`](evidence/base-series/llvm-96bcbbe63379f1cb45e1c08f3ff7aa98abcb6a90.spec) | 22.1.8-2.3 | [Yes](evidence/base-series/llvm-96bcbbe63379f1cb45e1c08f3ff7aa98abcb6a90.spec), [log lld](evidence/base-series/20261125.131555-llvm-log.txt) | ld.lld expected |
| 20261125.131623 | [`3bf2e511e562`](evidence/base-series/llvm-3bf2e511e562a4b434ebe0cfffc84fb694c897f5.spec) | 22.1.8-2.3 | [Yes](evidence/base-series/llvm-3bf2e511e562a4b434ebe0cfffc84fb694c897f5.spec), [log lld](evidence/base-series/20261125.131623-llvm-log.txt) | ld.lld expected |
| 20261125.143635 | [`7a54d3ff4984`](evidence/base-series/llvm-7a54d3ff49841eb4753453813ed68d9f2e63d405.spec) | 22.1.8-2.1 | [No](evidence/base-series/llvm-7a54d3ff49841eb4753453813ed68d9f2e63d405.spec), [log unset](evidence/base-series/20261125.143635-llvm-log.txt) | ld.bfd expected |
| 20261126.003222 | [`61ef5d31ca91`](evidence/base-series/llvm-61ef5d31ca91025c414c748477bef0c64ddfa67c.spec) | 22.1.8-1.11 | [No](evidence/base-series/llvm-61ef5d31ca91025c414c748477bef0c64ddfa67c.spec), [log unset](evidence/base-series/20261126.003222-llvm-log.txt) | ld.bfd expected |
| 20261126.020734 | [`f346dd75e87d`](evidence/base-series/llvm-f346dd75e87de324dc2abe61454ca1c49969d12d.spec) | 22.1.8-1.6 | [Yes](evidence/base-series/llvm-f346dd75e87de324dc2abe61454ca1c49969d12d.spec), [log lld](evidence/base-series/20261126.020734-llvm-log.txt) | ld.lld expected |
| 20261126.113801 | [`de305f2c4de2`](evidence/base-series/llvm-de305f2c4de2721c7aeb5a677cd0ee32c3be505c.spec) | 22.1.8-2.1 | [Yes](evidence/base-series/llvm-de305f2c4de2721c7aeb5a677cd0ee32c3be505c.spec), [log lld](evidence/base-series/20261126.113801-llvm-log.txt) | ld.lld expected |
| 20261126.122354 | [`4080f55abfc7`](evidence/base-series/llvm-4080f55abfc7c48097c9bd7fdbf9334e37c661af.spec) | 22.1.8-2.1 | [No](evidence/base-series/llvm-4080f55abfc7c48097c9bd7fdbf9334e37c661af.spec), [log unset](evidence/base-series/20261126.122354-llvm-log.txt) | ld.bfd expected |
| 20261127.024935 | [`de305f2c4de2`](evidence/base-series/llvm-de305f2c4de2721c7aeb5a677cd0ee32c3be505c.spec) | 22.1.8-2.1 | [Yes](evidence/base-series/llvm-de305f2c4de2721c7aeb5a677cd0ee32c3be505c.spec), [log lld](evidence/base-series/20261127.024935-llvm-log.txt) | ld.lld expected |
| 20261127.093703 | [`a752ddf8e826`](evidence/base-series/llvm-a752ddf8e826ab70bffe2354619a7f9977513764.spec) | 22.1.8-2.1 | [No](evidence/base-series/llvm-a752ddf8e826ab70bffe2354619a7f9977513764.spec), [log unset](evidence/base-series/20261127.093703-llvm-log.txt) | ld.bfd expected |
| 20261127.122133 | [`de305f2c4de2`](evidence/base-series/llvm-de305f2c4de2721c7aeb5a677cd0ee32c3be505c.spec) | 22.1.8-2.3 | [Yes](evidence/base-series/llvm-de305f2c4de2721c7aeb5a677cd0ee32c3be505c.spec), [log lld](evidence/base-series/20261127.122133-llvm-log.txt) | [ld.lld probed](evidence/base-series/20261127.122133-armv7l-driver.txt) |
| 20261127.134540 | [`61ef5d31ca91`](evidence/base-series/llvm-61ef5d31ca91025c414c748477bef0c64ddfa67c.spec) | 22.1.8-1.7 | [No](evidence/base-series/llvm-61ef5d31ca91025c414c748477bef0c64ddfa67c.spec), [log unset](evidence/base-series/20261127.134540-llvm-log.txt) | [ld.bfd via ld probed](evidence/base-driver/armv7l-driver.txt) |
| 20261130.081514 | [`83fc3e2a800a`](evidence/base-series/llvm-83fc3e2a800afcbf298ecf13e870a3a74dc546e9.spec) | 22.1.8-2.1 | [Yes](evidence/base-series/llvm-83fc3e2a800afcbf298ecf13e870a3a74dc546e9.spec), [log lld](evidence/base-series/20261130.081514-llvm-log.txt) | ld.lld expected |
| 20261130.081602 | [`96bcbbe63379`](evidence/base-series/llvm-96bcbbe63379f1cb45e1c08f3ff7aa98abcb6a90.spec) | 22.1.8-2.1 | [Yes](evidence/base-series/llvm-96bcbbe63379f1cb45e1c08f3ff7aa98abcb6a90.spec), [log lld](evidence/base-series/20261130.081602-llvm-log.txt) | ld.lld expected |
| 20261130.081629 | [`3bf2e511e562`](evidence/base-series/llvm-3bf2e511e562a4b434ebe0cfffc84fb694c897f5.spec) | 22.1.8-2.1 | [Yes](evidence/base-series/llvm-3bf2e511e562a4b434ebe0cfffc84fb694c897f5.spec), [log lld](evidence/base-series/20261130.081629-llvm-log.txt) | ld.lld expected |
| 20261130.105913 | [`660f674c1793`](evidence/base-series/llvm-660f674c17935bb7895ddf120a11fbc4ff754ca3.spec) | 22.1.8-2.1 | [Yes](evidence/base-series/llvm-660f674c17935bb7895ddf120a11fbc4ff754ca3.spec), [log lld](evidence/base-series/20261130.105913-llvm-log.txt) | ld.lld expected |
| 20261130.111407 | [`f43e4375d955`](evidence/base-series/llvm-f43e4375d955da7460d66e1f8566b71b5e5d21c7.spec) | 22.1.8-2.1 | [No](evidence/base-series/llvm-f43e4375d955da7460d66e1f8566b71b5e5d21c7.spec), [log unset](evidence/base-series/20261130.111407-llvm-log.txt) | ld.bfd expected |
| 20261130.133648 | [`f048dbf831b3`](evidence/base-series/llvm-f048dbf831b3ccb3b46ca3bd57c43d517aa7137b.spec) | 22.1.8-2.1 | [Yes](evidence/base-series/llvm-f048dbf831b3ccb3b46ca3bd57c43d517aa7137b.spec), [log lld](evidence/base-series/20261130.133648-llvm-log.txt) | [ld.lld probed](evidence/base-series/20261130.133648-armv7l-driver.txt) |

The `20261130.105913` manifest names `61ef5d31…`, while its published Clang and LLVM RPM metadata both name `660f674c…` and the ARMv7l build log passes `CLANG_DEFAULT_LINKER=lld`. The table uses the RPM VCS and preserves the manifest revision in the CSV. [Manifest](evidence/base-series/20261130.105913-manifest.xml) · [RPM metadata receipt](evidence/base-series/catalog.json) · [ARMv7l LLVM log](evidence/base-series/20261130.105913-llvm-log.txt)

Gerrit 362074 was merged into `tizen_base` on **2026-11-19 at 04:14:00 UTC**. Base `20261127.134540` carries the November 27 13:45:40 snapshot ID. Its published ARMv7l log records the actual `llvm.spec` build start at **2026-11-28 04:58:13 UTC**, and the RPM write 6,985 seconds later. Its manifest pinned `61ef5d31…`, so the earlier Gerrit merge did not enter this build. [Gerrit merge event](evidence/base-series/gerrit-362074-merge.json) · [Published ARMv7l build clock](evidence/base-series/20261127.134540-llvm-log.txt)

**Next Unified Base reference.** Use the published `tizen-base-toolchain_20261127.122133` for the next LLD-default comparison. Its native ARMv7l Clang selects the matching `ld.lld`, and the manifest includes the elfutils and libtirpc compatibility revisions and split ICU data. Before counting rebuilt Unified packages, check that their actual accelerator driver also selects LLD and run the DBus positive control below. The newest RBS snapshot `20261130.133648` likewise selects native LLD, but its x86_64 failure directory lists elfutils, libtirpc, keyutils, ncurses and zlib. To use that LLVM revision, rebuild Base with the affected recipes fixed and verify successful package output before starting Unified. [122133 manifest](evidence/base-series/20261127.122133-manifest.xml) · [122133 ARMv7l driver probe](evidence/base-series/20261127.122133-armv7l-driver.txt) · [133648 x86_64 failure index](evidence/base-series/20261130.133648-x86_64-failed-index.html)

### Shipped ELF files without a GNU Build ID

| Image | Shipped ELF instances without a GNU Build ID | Share |
| --- | ---: | ---: |
| tizen-headed-armv7l | 2,807 / 3,200 | 87.72% |
| tizen-headed-aarch64 | 2,800 / 3,189 | 87.80% |
| tizen-headless-armv7l | 2,275 / 2,351 | 96.77% |
| tizen-headless-aarch64 | 2,275 / 2,349 | 96.85% |
| tizen-boot-armv7l-rpi | 27 / 88 | 30.68% |
| tizen-boot-aarch64-rpi | 27 / 96 | 28.12% |
| Combined | 10,211 / 11,273 | 90.58% |

Counts are per shipped ELF observation in scanned partitions. To have this Clang toolchain request a GNU Build ID by default, configure LLVM's Clang build with `-DENABLE_LINKER_BUILD_ID=ON`. A recipe can request one with `-Wl,--build-id` in `LDFLAGS`. Verify the rebuilt file with `readelf -n`. The Build ID does not identify the linker. [Clang's CMake setting](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.8/clang/CMakeLists.txt) · [Per-image counts](evidence/base-series/shipped-build-id-counts.csv)
<!-- BASE-SERIES-END -->

## Inputs and verification method

The supplied v1.0 archive SHA256 is `5bc551cd59b990e154ab5adcc5bd97898e16df8b1abd356debe1ec2854606f07`. The extracted v1.0 script SHA256 is `1d453a0f6659802b255e7a92470a190fc98ac19ed528f1d9bd23b7346a4b6619`. The initial audit patches established the reviewed v1.0-derived baseline, with all eight original fixtures passing after each patch. Seven release patches then produced v1.1. Claude's two final patches produced v1.1.1, which handles Python 3.8 socket timeouts without caching partial log excerpts and includes the reviewed method and usage documentation. Replaying the nine release patches reproduced the published tool and self-test sources byte for byte. [Patch history](../../tool/lld-verify/CHANGES.md) · [Original checksums](evidence/tool-files.sha256) · [Release checksums](evidence/v111-tool-files.sha256) · [Exact replay commands](REPLAY.md)

The v1.1.1 self-test passed **10/10 fixtures on Python 3.8.20 and Python 3.12.3**, including the CRC-verified debuglink positive case and the deliberately different CRC that must be rejected. A new run on the same headed ARMv7l archive matched the baseline for **all 3,200 rows, with 0 differences** in verdict, evidence class, or RPM ownership. The comparator keys rows by image, partition, path and SHA256, and also checks row membership. [Python 3.8 self-test](evidence/v111-selftest-python3.8/run.log) · [Python 3.12 self-test](evidence/v111-selftest-python3.12/run.log) · [Regression summary](evidence/v111-regression/regression-summary.txt) · [Regression diff](evidence/v111-regression/regression-diff.csv)

The release stores large CSVs as gzip streams. The published copies are the [combined inventory](out/combined/files.csv.gz), [file comparison](out/file-comparison.csv.gz), [file exceptions](out/file-exceptions.csv.gz), [exception evidence](out/exception-evidence.csv.gz), [reviewed exception evidence](out/exception-evidence-reviewed.csv.gz) and [per-file calibration](calibration/archive-per-file.csv.gz). Their original CSV names appear in the archived report links.

For direct ELF files, a shipped or verified debuginfo `.comment` linker line or linker-specific note is positive evidence. A plain `Linker: LLD 22.1.8` corresponds to the expected-version bucket. The marker alone does not encode the LLVM commit or prove that RELR, ICF or GC ran. Matching debug files are validated by Build ID and/or GNU debuglink CRC. `NOT-LLD` based on a compiler ident without a linker marker is a deduction. `UNKNOWN` means the inspected artifacts did not identify a linker. `RELOCATABLE` records ELF type and is evaluated independently using the target's final link or Kbuild evidence.

## Old image calibration

**Calibration is limited to archived-observation replay.** The two old headed archives returned HTTP 404 from the publication, archive and CDN paths, and no matching cached tarballs were found in the scoped work locations. A fresh old-image run requires the exact two tarballs and their matching package and debuginfo repositories. [Publication receipts](calibration/archived-image-availability.tsv) · [CDN receipts](calibration/archived-cdn-availability.tsv)

The fallback replays the classifier rules on **6,203 archived ELF observations** from those exact release and profile IDs. The comparison key is image, partition, path and SHA256. Both rule variants use the original archived shipped observations and previously matched debuginfo rather than accessing vanished RPMs for a new lookup. [Full cross-tab](calibration/archive-agreement.csv) · [Every comparison and reason](calibration/archive-per-file.csv)

| Rule replay | LLD 22.1.8 | Other LLD | NOT-LLD deduction | UNKNOWN | Observations |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original marker rules | 63 | 30 | 653 | 5,457 | 6,203 |
| Patched marker rules | 3,889 | 30 | 2,170 | 114 | 6,203 |

All 3,889 expected-positive rows agree with the earlier LLD-family confirmation. The original rules missed 3,826 of those positives because they did not use GNU debuglink CRC matching. A further 30 earlier LLD-family positives carry a different or annotated LLD marker. The strict version-sensitive category is `LLD-OTHER` for those files. The 1,964 compiler-ident deductions from the older layout-only group are still deductions. Cases involving exact earlier GNU ld replay, vendor bytes or no new verified debuginfo retain those distinctions in the full comparison.

**Planned positive control.** For the rebuilt image, first verify the published Base LLVM and Clang RPM VCS plus the accelerator payload. In clean ARMv7l and AArch64 native and accelerator build roots, run the same `<triple>-clang -### a.o -o a` with no linker flag and record the invoked `ld.lld` path, version and SHA256. Rebuild `dbus` on each architecture using normal recipe flags, capture its final link line, and require `Linker: LLD 22.1.8` in `dbus-daemon` or its CRC-verified paired debuginfo. Then scan the rebuilt image and compare the exact package and file against the current GNU ld.bfd case. [Current DBus file and debuginfo](evidence/debug-layout/receipt.json) · [Current ARMv7l package log](evidence/targeted-logs/unified-armv7l-dbus.txt) · [Current AArch64 package log](evidence/targeted-logs/unified-aarch64-dbus.txt)

## New image results

<!-- RESULTS-BEGIN -->
| Profile | ELF instances | Unique SHA256 | Expected LLD | Other LLD | NOT-LLD deduction | UNKNOWN | ET_REL | Other |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| tizen-headed-armv7l | 3,200 | 2,838 | 22 (0.69%) | 16 | 2,909 | 253 | 0 | 0 |
| tizen-headed-aarch64 | 3,189 | 2,830 | 22 (0.69%) | 13 | 2,904 | 250 | 0 | 0 |
| tizen-headless-armv7l | 2,351 | 2,005 | 0 (0.00%) | 0 | 2,118 | 233 | 0 | 0 |
| tizen-headless-aarch64 | 2,349 | 2,006 | 0 (0.00%) | 0 | 2,120 | 229 | 0 | 0 |
| tizen-boot-armv7l-rpi | 88 | 88 | 0 (0.00%) | 0 | 19 | 6 | 59 | OTHER 4 |
| tizen-boot-aarch64-rpi | 96 | 96 | 0 (0.00%) | 0 | 19 | 6 | 67 | OTHER 4 |
| Combined | 11,273 | 5,856 | 44 (0.39%) | 29 | 10,089 | 977 | 126 | OTHER 8 |

| Profile | Tarball SHA256 |
| --- | --- |
| tizen-headed-armv7l | `6b5ff820aff4c5c886f7b7c7ce527fab75575561cb350034c894e6d0e5092611` |
| tizen-headed-aarch64 | `c55b8e880e13223ee7cfd3f72ecb15183f96ac7ed4f8b6a64b4510d1a691c2a3` |
| tizen-headless-armv7l | `9cf44216635a78af168c23ec7de44364eff164a905969d9823501d5a01a07d1c` |
| tizen-headless-aarch64 | `013cbc6f3553e3c4f60590a9ec93310bd97aa5b8e7c228b86f64fbb5d3bb0a5d` |
| tizen-boot-armv7l-rpi | `cddb2d460830c57ed59bbc8bff20f319b5dcb8744f5d33ce0ef42f674bdadefa` |
| tizen-boot-aarch64-rpi | `740c40cf03b2850893c6ed6c7bb18dfbcb395057a240ea936cf188bccee2e68e` |

The combined run and six individual runs agree on every ELF identity, verdict, and RPM owner.

Named source-package verdict counts on the combined run are LLD 2, LLD-OTHER 1, NOT-LLD 539, RELOCATABLE-ONLY 1, UNKNOWN 10. The file inventory has 36 unassigned ELF instances. Per-image and combined counts include repeats across partitions and images. Unique counts use the ELF SHA256.
[Combined inventory](out/combined/) · [Machine-readable counts and per-verdict unique SHA256 counts](out/summary.json)

### Change since 20261120.082536

The [per-source-package transition table](out/source-package-transition.csv) has **1,131 package and architecture rows** covering 10,875 archived and 11,273 current instances. Its columns record the source package, image architecture, both verdict distributions, and the current causes. The old source-RPM names come from exact archived RPM URLs for 10,865 instances and from a unique current source-RPM match on the same source project for the other 10. The table retains each evidence class and its count when a source package has mixed output. [Archived RPM inventory](calibration/earlier-rpm-inventory.csv.gz) · [Mapping totals](evidence/default-linker/summary.json)

The file-level attachment preserves the separate same-image, partition and path comparison. A changed ELF with compiler-only evidence remains a regression candidate and an explicit alternate linker marker gives stronger attribution. 820 old paths have no current observation across the audited profiles. [Per-file transition attachment](out/file-comparison.csv) · [Historical identical-byte LLD evidence](out/same-byte-historical-lld.csv) · [Old-only paths](out/old-only-paths.csv)

### Package exceptions and fixes

Of the **10,259 previously undetermined instances**, **6,220** meet the requested rule for `toolchain default ld.bfd (CLANG_DEFAULT_LINKER unset)`. Each row has compiler idents and no linker marker in verified paired debuginfo, a complete architecture-specific log that wrote the exact source RPM, and a build-root line for Clang `22.1.8-1.7` or accelerator `0.4-1.2`. The log scan found no `-fuse-ld`, `--ld-path`, `LD=` or other explicit linker selection on these rows. This is package and artifact evidence for default selection. The individual ELF verdicts remain unchanged. There are 3,075 ARMv7l Unified, 3,067 AArch64 Unified, 18 ARMv7l Base and 60 AArch64 Base instances in this cause. The 78 Base instances meet the native Clang criterion and also have the older accelerator listed in their logs. [Per-ELF qualification and log lines](out/exception-evidence-reviewed.csv) · [Complete-log scan receipts](evidence/default-linker/log-review.jsonl)

A further **264** instances, all from `systemd`, have independent package-level ld.bfd evidence. Its logs contain `LD=ld` at ARMv7l L1059 and AArch64 L1062. Meson identifies `ld.bfd 2.43` for both C and C++ at ARMv7l L1156/L1166 and AArch64 L1153/L1163. The assignment and Meson results are recorded as a separate cause. The log sweep reached EOF for 1,056 URLs with a size and SHA256 receipt. The 32 nominal 404s resolved through alternate build-log names whose output lines identify the exact source RPM. [ARMv7l systemd log](https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219/builddata/buildlogs/standard/armv7l/succeeded/systemd.buildlog.txt) · [AArch64 systemd log](https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219/builddata/buildlogs/standard/aarch64/succeeded/systemd.buildlog.txt) · [Numbered evidence](out/exception-evidence-reviewed.csv)

| Cause | Instances out of 11,229 exceptions |
| --- | ---: |
| Toolchain default ld.bfd, `CLANG_DEFAULT_LINKER` unset | 6,220 |
| Package log identifies ld.bfd 2.43, `systemd` | 264 |
| Recipe forces GCC | 712 |
| Kernel Kbuild | 126 |
| Prebuilt, exact SRPM member SHA256 | 103 |
| Other build-system linker override | 29 |
| Undetermined | 3,775 |

| Remaining reason | Instances out of 3,775 | Evidence needed |
| --- | ---: | --- |
| Base build root used Clang `22.1.8-1.6` and accelerator `0.4-1.1` | 2,820 | Replay the compiler driver in the version-matched Base build root and check a final link. |
| No verified paired debuginfo | 927 | Match the exact debug member or capture the final link command. |
| No source package build-log URL | 26 | Recover the source RPM owner and its architecture log. |
| Verified debuginfo has no compiler ident | 2 | Capture the output's verbose final link and linker binary. |

These 11,229 instances span 1,099 source-package and architecture groups. The recipe pass retrieved 571/572 specs matching the source revision. [Per-package causes and fixes](out/exception-packages-reviewed.csv) · [Per-file evidence and unresolved reason](out/exception-evidence-reviewed.csv) · [SRPM SHA256 proof](out/srpm-byte-matches.csv) · [Recipe receipts](evidence/specs/receipts.json)
<!-- RESULTS-END -->

Chromium's published SRPM is 7.37 GB. The precise recipe remains open after the bounded SRPM pass and public source URL checks. Retrieve `packaging/chromium-efl.spec` at `ddd1009452ea79f932dc850582fdaa3e9980effb` from an authenticated Tizen source mirror, and compare its GN toolchain configuration with the captured build lines. Its vendor linker marker is direct ELF evidence. [Public source URL checks](evidence/specs/chromium-source-url-probes.tsv) · [SRPM receipt](evidence/specs/receipts.json)

All 126 relocatable RPi module files have corresponding `LD [M]` actions in the current logs. ARMv7l has 52 in-tree and seven `linux-tizen-modules` outputs. AArch64 has 60 in-tree and seven `linux-tizen-modules` outputs. Their logged `LLVM=1` build phases select `ld.lld` through Kbuild. The table reports these as `RELOCATABLE` because their evidence comes from the build, independently of the executable/DSO marker. [Kbuild LLVM selection](https://docs.kernel.org/kbuild/llvm.html#the-llvm-argument) · [Per-module log references](out/exception-evidence.csv)

`nntrainer` still selects GCC and GNU ld.bfd 2.43 in the revised snapshot. Meson records the C and C++ linker at lines 642 and 644 on ARMv7l and lines 556 and 558 on AArch64. Toybox's Base logs record Clang 22.1.8-1.6 in the package build root and already stripped applets. The newer 1.7 driver probe does not settle Toybox's final link. Its exact build-root replay and unstripped executable would close that item. [ARMv7l nntrainer build log](https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219/builddata/buildlogs/standard/armv7l/succeeded/nntrainer.buildlog.txt) · [AArch64 nntrainer build log](https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219/builddata/buildlogs/standard/aarch64/succeeded/nntrainer.buildlog.txt) · [ARMv7l Toybox excerpt](evidence/targeted-logs/base-armv7l-toybox.txt) · [AArch64 Toybox excerpt](evidence/targeted-logs/base-aarch64-toybox.txt)

## 4a Raspberry Pi identity and file hashes

The Raspberry Pi at `192.168.108.25` reports `tizen-unified-toolchain_20261130.074219_tizen-headed-armv7l` in both release files. The board architecture is ARMv7l and `/etc/info.ini` independently reports snapshot `20261130.074219`. This matches the headed image published by QB 1243921. The SDB session ran as `5001/owner`, and the SSH connection on port 22 was refused. [Board identity and mount table](board/identity.txt) · [Published build XML](evidence/new/build.xml) · [SSH probe](board/ssh-readonly-probe.txt)

All 1,248/1,248 installed RPM name and architecture pairs match the headed manifest by version and release. The headed manifest has 1,250 entries. Its two image-only entries are `crossgen2-mic.noarch` and `patchelf.armv7l`. The RPi boot manifest has 157 entries, of which 117 match the RPM database and 40 describe entries absent from that database. The manifests omit the RPM epoch and the board capture preserves it. [Installed RPMs](board/rpm.tsv) · [RPM comparison](board/rpm-comparison.csv)

The ELF scan traversed `/`, including the separately mounted `/opt`, and pruned `/proc`, `/sys` and `/dev`. It visited 11,234 regular paths, recorded 402 unreadable regular paths and hashed 2,954 readable ELF paths with zero SHA256 failures. A separate traversal captured 458 permission-denied diagnostics. The table's denominators are readable board paths for the board columns and published ELF instances for the image columns. Directory normalization uses the board's verified `/bin`, `/sbin`, `/lib` and `/lib/modules` aliases. [Raw ELF scan](board/elf-scan.tsv) · [Traversal diagnostics](board/find-access.txt) · [Mount and alias evidence](board/runtime-core.txt)

| Comparison | Board paths | Image instances | Matched on each side | Different SHA256 on either side | Board-only | Image-only |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Exact stored paths, both published profiles | 2,954 | 3,288 | 2,895 | 0 | 59 | 393 |
| Verified board aliases, both published profiles | 2,954 | 3,288 | 2,954 | 0 | 0 | 334 |
| Verified board aliases, mounted image partitions | 2,954 | 3,085 | 2,954 | 0 | 0 | 131 |

All 59 exact-path differences gained a byte-for-byte match after applying the board's verified aliases. The mounted-partition comparison covers rootfs, system-data, HAL and modules. The other 203 published instances are from archive partitions such as the boot FAT or ramdisk and recovery trees outside this live comparison. All 131 live image-only observations are rootfs paths. The scan explicitly reported 35 of them unreadable. Path absence remains unverified for the 96 others under the restricted traversal. [Comparison rows and SHA256s](board/elf-comparison.csv) · [Unreadable paths](board/elf-access.csv)

## 4b Running kernel and modules

`/proc/version` reports `6.12.80-arm-rpi4-v7l` compiled by Clang 22.1.8 and linked by LLD 22.1.8. `/proc/config.gz` and three probed build or installed config paths were absent. The runtime `CONFIG_LD_IS_LLD`, `CONFIG_LLD_VERSION`, `CONFIG_CC_IS_CLANG` and `CONFIG_LTO_*` values therefore remain unverified. [Kernel capture](board/runtime-core.txt)

All 10/10 names in `/proc/modules` have corresponding `.ko` files with matching installed paths and SHA256s in the 59-member ARMv7l RPi module inventory. The corresponding logs record `LLVM=1` plus the individual `LD [M]` outputs for all 10. Four entries come from `arm-rpi4-linux-kernel-modules` and six from `linux-tizen-modules-rpi4`. This connects the loaded names to byte-identical installed files and their Kbuild actions. The image classifier retains `RELOCATABLE` for these modules. [Per-module local and published hashes, package names, log URLs and line numbers](board/loaded-modules.csv)

## 4c Mapped ELF objects · deferred to the rebuilt image

Whole-board runtime coverage is deferred until the rebuilt image can be inspected through a privileged read-only session. The current image's SDB session enumerated 150 process directories. It opened 148 `maps` files and obtained 14 file-backed segments and one `exe` target, all for the collector shell. Two enumerated `maps` files were denied. A direct probe of PID 1's `maps` and `exe` was also denied. Five unique objects were identified by device and inode, rehashed while sampling their paths and matched to the published image. The result below covers only the visible SDB collector. [Process visibility](board/process-visibility.csv) · [PID 1 probe](board/capabilities.txt) · [Raw maps and sampled hashes](board/runtime-processes.txt)

| Verdict | Unique objects out of 5 |
| --- | ---: |
| LLD 22.1.8 | 0 |
| Other LLD version | 0 |
| NOT-LLD | 5 |
| Unknown or unresolved | 0 |

The five findings are `bash` from `bash-3.2.57-1.6`, `ld-linux.so.3`, `libc.so.6` and `libnss_compat.so.2` from `glibc-2.40-1.8`, and `libgcc_s.so.1` from `libgcc-14.2.0-1.7`. Every row records the user process `21376/bash`. To measure whole-board runtime coverage, capture `/proc/*/maps` and `exe` from an existing privileged read-only console and repeat the inode and SHA256 join against these manifests. [Every observed object outside expected LLD](board/runtime-outside-lld.csv)

## 4d Boot smoke check · deferred to the rebuilt image

The complete smoke check is deferred to a privileged read-only session on the rebuilt image. On the current image, `systemctl --failed` returned zero failed units. The boot error journal could not be opened by this SDB account. The visible kernel ring buffer held 707 prioritized records, including one at severity error or higher. [Commands and raw output](board/runtime-core.txt) · [Numbered smoke findings](board/smoke-lines.csv)

```text
<3>[   12.374989] brcmfmac: brcmf_sdio_htclk: HT Avail timeout (1000000): clkctl 0x50
```

The line reports a Broadcom SDIO clock-readiness timeout during device initialization. The running module's filename and installed bytes agree with the logged Kbuild result. The captured error supplies no evidence of a loader, relocation, or unresolved-symbol failure. The kernel log had 0/707 records matching any of the six requested strings. The journal needs a read-only `journalctl -b -p err` capture under an account that can open the system journal before it can be assessed. [Keyword counts and command statuses](board/summary.json)

The previous capture left one helper at `/tmp/lld-board.XXjUMC2c/processes.sh` after Smack denied removal. The captured mount table shows `/tmp` on `tmpfs` at line 69, so the helper and its parent directory will disappear at the next reboot. This review used the saved board evidence. [Captured /tmp mount](board/identity.txt#L69) · [Earlier cleanup result](board/helper-cleanup.txt) · [Last presence check](board/helper-final-check.txt)
