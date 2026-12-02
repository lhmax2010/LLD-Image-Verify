# Unified LLD verification · QuickBuild 1244989

**Tizen LLD 22.1.8 is confirmed in 6,489/11,273 (57.56%) scanned ELF instances**, up from 44/11,273 (0.39%) in QB 1243921. The adjusted Unified-only share is **6,489/6,815 (95.22%)** for the expected marker and **6,644/6,815 (97.49%)** for the LLD family, compared with **6,892/7,071 (97.47%)** in the 20261120 Unified audit. Both D-Bus canaries pass.

## Six-image comparison

The two QB columns count the unannotated `Linker: LLD 22.1.8` marker. The 20261120 column uses the archived audit’s LLD-family classification, which also includes other LLD versions and independently verified module links. Counts are installed ELF instances in scanned partitions. The same file in several images or partitions counts as several instances.

| Image | QB 1244989 Tizen LLD 22.1.8 | Current NOT-LLD | QB 1243921 Tizen LLD 22.1.8 | Previous NOT-LLD | 20261120 LLD family |
|---|---:|---:|---:|---:|---:|
| tizen-boot-aarch64-rpi | 19/96 (19.79%) | 0 | 0/96 (0.00%) | 19 | 93/97 (95.88%) |
| tizen-boot-armv7l-rpi | 19/88 (21.59%) | 0 | 0/88 (0.00%) | 19 | 85/89 (95.51%) |
| tizen-headed-aarch64 | 1,876/3,189 (58.83%) | 1,050 | 22/3,189 (0.69%) | 2,904 | 1,955/3,096 (63.15%) |
| tizen-headed-armv7l | 1,883/3,200 (58.84%) | 1,048 | 22/3,200 (0.69%) | 2,909 | 1,964/3,107 (63.21%) |
| tizen-headless-aarch64 | 1,346/2,349 (57.30%) | 774 | 0/2,349 (0.00%) | 2,120 | 1,398/2,242 (62.36%) |
| tizen-headless-armv7l | 1,346/2,351 (57.25%) | 772 | 0/2,351 (0.00%) | 2,118 | 1,397/2,244 (62.25%) |
| **All six** | **6,489/11,273 (57.56%)** | **3,644** | **44/11,273 (0.39%)** | **10,089** | **6,892/10,875 (63.37%)** |

On the same Unified owner basis as QB 1243921, v1.1.1 initially reports **6,463/6,789 (95.20%)** for this run and **44/6,789 (0.65%)** for QB 1243921. A second pass checked the installed NEVRA and VCS against the published RPM, verified the whole RPM checksum, and matched the file SHA256 to the RPM member digest. It assigns the remaining **26/26 LLD-positive** instances to Unified. Sixteen have one matching binary RPM, including the common-profile filenames rewritten during image assembly. Ten have two matching binary RPMs with the same source RPM, which establishes source-level attribution. The adjusted result is **6,489/6,815 (95.22%)**. The raw verifier outputs are preserved. [Per-image counts](out/per-image.csv) · [Scope counts](out/summary.json) · [Recovered owner receipts](evidence/recovered-rpm-owners.json)

The current whole-image LLD-family count is **6,644/11,273 (58.94%)**, consisting of 6,489 Tizen-version markers, 29 separately counted Chromium LLD markers and 126 verified RPi Kbuild module links. Both boot images therefore have a much higher LLD-family share than their marker-only rows. ARMv7l has 78/88 and AArch64 has 86/96. The module proof records `LLVM=1` and `LD [M]` for each installed module in the non-RT RPi build phase. [Module and other linker evidence](out/exception-instances.csv.gz) · [Published ARMv7l Kbuild context](evidence/exception-logs/armv7l-linux-rpi-context.txt) · [Published AArch64 Kbuild context](evidence/exception-logs/aarch64-linux-rpi-context.txt)

The verifier lists two headed `user` partitions as unscanned F2FS. Their contents are outside these counts. The raw classes are 6,489 expected LLD, 29 other LLD, 3,644 compiler-ident deductions recorded as NOT-LLD, 8 other linker markers, 126 relocatables, and 977 unknown. [Verifier summary](out/combined/summary.txt)

## Inputs and toolchain

QB 1244989 completed successfully. The overview publishes `tizen-unified-toolchain_20261201.085118`. Job log L4110 names the same target, L4118 resolves the Base repository to `tizen-base-toolchain_20261127.122133/repos/standard`, and the published `build.xml` records both exact IDs. The Unified source reference was `20261127.023012` with explicit package revisions in the captured overview. [QB 1244989](https://quickbuild.tizen.org/build/1244989/overview) · [QB full log](captures/1244989/full-log.txt) · [Published build metadata](evidence/new/build.xml)

The scan used the published v1.1.1 verifier whose SHA256 is `9c3a55277b23f996e114e36c69da22161ddb94f3990672d8bd5ff08fff2f230b`. All six tarballs matched their published SHA256 values. One invocation received an explicit `--package-list` and `--image-manifest` for each ordered `--image`. Package lists restrict owners to the installed release and architecture. The manifests give the partition mount paths. The scan used three workers in a single 60% CPU quota scope with a 2 GiB hard memory ceiling, no extra swap and idle I/O. [Verified input metadata and checksums](evidence/new/) · [Exact command and scan log](out/combined/) · [Released verifier](https://github.com/lhmax2010/LLD-Image-Verify/tree/lld-verify-v1.1.1/tool/lld-verify)

| Check | ARMv7l | AArch64 |
|---|---|---|
| D-Bus root kept Clang/LLVM/libllvm 22.1.8-2.3 | L196/L193/L120 | L209/L205/L159 |
| D-Bus root kept clang-accel 0.4-2.2 | L91 | L101 |
| Representative Meson C and C++ linker checks | Wayland L325/L366 show `ld.lld 22.1.8` | PulseAudio L574/L576 show `ld.lld 22.1.8` |

[D-Bus ARMv7l log](evidence/dbus/armv7l-dbus-buildlog.txt) · [D-Bus AArch64 log](evidence/dbus/aarch64-dbus-buildlog.txt) · [Wayland ARMv7l log](evidence/dbus/armv7l-wayland-buildlog.txt) · [PulseAudio AArch64 log](evidence/dbus/aarch64-pulseaudio-buildlog.txt)

## D-Bus positive control

Both published D-Bus RPMs are `1.12.20-3` at `platform/upstream/dbus#29ef2b8176b2f0721c14fca152525de5eaf827a8`. The check SHA256-verified the binary and debuginfo RPMs against repository metadata, extracted `/usr/bin/dbus-daemon` and `/usr/lib/debug/usr/bin/dbus-daemon.debug`, and computed CRC32 over the debug file's full bytes. The stripped executable supplies `.gnu_debuglink` and has no GNU Build ID on either architecture. The image executable SHA256 matches the published RPM member. [Canary RPM receipts](evidence/dbus/rpm-canary-receipts.json) · [Image-level matches](out/dbus-image-canary.csv)

| Architecture | Shipped debuglink CRC32 | Computed debuginfo CRC32 | Verified debug `.comment` |
|---|---|---|---|
| ARMv7l | `ffb91b3c` | `ffb91b3c` | `Linker: LLD 22.1.8` |
| AArch64 | `9b9ad981` | `9b9ad981` | `Linker: LLD 22.1.8` |

[ARMv7l readelf](evidence/dbus/armv7l-readelf.txt) · [AArch64 readelf](evidence/dbus/aarch64-readelf.txt)

Libtool's D-Bus configure probe names `/usr/bin/ld` at ARMv7l L532 while the verified D-Bus ELF contains the LLD marker. A libtool detector line can name a different search result from the one used by the actual compiler-driven final link. The exception table therefore uses target link evidence or clearly labeled deductions.

The image-level canary passed in **4/4 occurrences** across the headed and headless profiles. The [RPM VCS receipt](evidence/dbus/rpm-vcs.txt) records the same full source revision for each binary and debuginfo RPM.

## Remaining source packages

The [per-source-package table](out/remaining-source-packages.csv) enumerates **all 210 repository/source/architecture groups with observations outside the expected marker**. Each row includes its ELF denominator, expected LLD count, remaining verdict and cause counts, the source VCS and numbered log evidence where available. The [per-instance evidence](out/exception-instances.csv.gz) covers **4,784/11,273** observations outside that marker. It preserves the raw verdict and distinguishes verified linkage, provenance and deductions. The cause sweep read 204 complete logs, 2 capped OpenBLAS logs and 2 HTTP 404s for the headless deviced backend. [Log receipts](evidence/exception-log-receipts.json)

| Remaining class or cause | Instances / 4,784 outside expected marker | Evidence |
|---|---:|---|
| Base build root used pre-2.3 Clang or an earlier accelerator | 2,716 | Compiler-ident deductions with the older root and Clang use documented in current package logs. The root version establishes provenance. A displayed release alone does not identify the executed linker. |
| GCC-selected recipe or build system | 906 | 880 Base and 26 Unified observations with current compiler selection. Unified includes 14 nntrainer, 8 yaca and 4 OpenBLAS. nntrainer’s ARMv7l log L537 selects target GCC and L555 reports ld.bfd 2.43. |
| GNU Fortran final link | 4 | Further OpenBLAS observations with a matching gfortran target-link command. |
| Prebuilt, exact source-member SHA256 | 103 | 93 Unified-owned and 10 without a recovered binary RPM owner. The source-member proof covers STT/TTS/VC, RPi firmware and homescreen payloads among others. |
| Prebuilt GLM engine | 2 | The source RPM installs an existing architecture-specific .so and RPM then splits out debuginfo. |
| Repackaged Base glibc debuginfo | 8 | tizen-debug compresses previously built Base debug ELFs from glibc-debuginfo. |
| Toybox applets already stripped | 760 | The current Base RPM logs identify the exact applet paths as already stripped. Their final linker remains unverified. |
| No verified debuginfo match | 106 | 92 Base and 14 Unified. The scanner had a lookup key but could not verify a matching member. |
| No Build ID or debuglink | 24 | The remaining non-Toybox, non-prebuilt instances lack a debuginfo lookup key. |
| Chromium bundled LLD | 29 | Annotated LLD 22.0.0 markers. |
| RPi kernel and external modules | 126 | LLVM=1 and matched LD [M] commands verify the module link separately. |

**Newly established causes.** On ARMv7l, tizen-debug L20 downloads the Base glibc-debuginfo and L217/L219 run `eu-elfcompress` into the new RPM. The matching AArch64 lines are L20 and L204/L206. The QB 1243921 logs show the same packaging operation with the then-current Base. For GLM, CMakeLists.txt L36 installs the prebuilt library from `lib/${ARCH}/`. The current log shows an empty make stage and that install. The installed .text and .rodata SHA256 match the source-RPM member on both arches. The image binaries also match QB 1243921 byte for byte. These findings resolve prior ambiguities and show no newly introduced linker choice in these two packages. [Current and previous tizen-debug lines and GLM receipts](evidence/special-cases/) · [GLM CMake install rule](evidence/special-cases/ise-engine-glm-CMakeLists.txt#L36)

**Other expected leftovers.** All **264/264** observed systemd-source ELFs have the expected CRC-verified marker. Although the current environment prints LD=ld at ARMv7l L1095 and AArch64 L1084, Meson actually detects LLD 22.1.8 at ARMv7l L1192/L1202 and AArch64 L1175/L1185. No Rust-named source RPM appears in this image inventory, and none of the 42 Unified NOT-LLD rows has a Rust linker cause. This image result gives no coverage for off-image Rust RPMs. Base still has **0/4,448** expected-version markers, with 3,596 compiler-ident deductions and 852 unknowns. For example, the Base ARMv7l libsndfile, ICU and Boost logs show Clang 22.1.8-1.6. Util-linux shows 22.1.8-2.2 and accelerator 0.4-2.1. [Systemd and Base package logs](evidence/exception-logs/) · [Per-source table](out/remaining-source-packages.csv)

Board checks remain deferred until this image is flashed. The investigation made no QuickBuild or repository changes.
