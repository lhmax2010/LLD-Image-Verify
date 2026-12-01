# lld_verify 1.1.1: which files in a Tizen image were linked by LLD

`lld_verify.py` takes an image and the snapshot it was built from. It checks every ELF executable, shared library and relocatable object in the image and reports, per file and per source package, whether LLD linked it, with the evidence and RPM owner for each verdict.

## How a verdict is reached

LLD always appends `Linker: LLD <version>` to the `.comment` section of every executable and shared library it links. GNU ld.bfd writes no linker line, gold adds a `.note.gnu.gold-version` section, and mold writes `mold <version>`. Tizen packaging strips `.comment` from shipped files, but the debuginfo RPM keeps it. On Tizen, most shipped ELF files have **no GNU build-id**, so the debuginfo is usually found through `.gnu_debuglink` instead: the tool looks up `/usr/lib/debug/<dir>/<debuglink name>` in the debug repo and accepts it only if its CRC32 equals the CRC stored in the shipped file. When the shipped file also has a build-id, the debug file must match both. A path match alone is never accepted.

| Step | Check | Verdict |
|---|---|---|
| 1 | `.note.go.buildid` in the shipped file | `GO-LINKER` (Go toolchain) |
| 2 | `.note.gnu.gold-version` | `GOLD` |
| 3 | Shipped file still has `.comment` with a linker line | `LLD`, `LLD-OTHER`, `MOLD` or `OTHER` |
| 4 | ELF type is relocatable (`ld -r`: kernel modules, objects) | `RELOCATABLE`: LLD writes no line for these, so use the kernel build log |
| 5 | Verified debuginfo (build-id and/or debuglink CRC; Unified repo, then Base) has a linker line or gold note | `LLD`, `LLD-OTHER`, `GOLD`, … |
| 6 | Verified debuginfo `.comment` has compiler idents (`GCC:`, `clang version`, `rustc version`) but no linker line | `NOT-LLD` |
| 7 | Shipped `.comment` has compiler idents but no linker line, and no verified debuginfo | `NOT-LLD` |
| 8 | None of the above | `UNKNOWN` |

- **`LLD`** means the Tizen LLD build: the expected version with no annotation. Use `--expected-lld 22.1.8`; otherwise the tool takes the most common plain version.
- **`LLD-OTHER`** means a different LLD, such as Rust's bundled `rust-lld` (`Linker: LLD 20.1.8 (/checkout/...)`) or Chromium's bundled LLD. These are counted separately on purpose.
- **Hints** (they don't change the verdict): `foreign-arch` (machine differs from the image), `foreign-toolchain` (Red Hat, Debian, Ubuntu, Linaro or crosstool GCC strings, which usually means a prebuilt file), `old-tizen-gcc`, and `no-rpm-owner` (file created at image build time).

For each source package that has a non-LLD or unknown file, the tool also searches the package's published build log. It extracts the lines that show how linking was set up: `export CC=`, CMake/Meson compiler and linker detection, `-fuse-ld=`, `--ld-path=`, libtool's `ld used by`, GN `is_clang`/`use_lld`, Kbuild `LLVM=1`/`LD=`, explicit `gcc`/`g++ -shared` links, rustc `-C linker=`, and the toolchain packages in the build root. It also reads each Base `llvm` build log and reports whether `-DCLANG_DEFAULT_LINKER` is set. That setting is what makes Clang use LLD when a package doesn't ask for it.

## Requirements

- Linux and Python 3.8 or newer (standard library only).
- `debugfs` from `e2fsprogs` for ext4 partitions, `mcopy` from `mtools` for FAT boot partitions, and `unmkinitramfs` from `initramfs-tools-core` for ramdisk images. No root or mounting needed. The tool stops with the package name if one of them is needed and missing.
- For zstd-compressed RPMs: the Python `zstandard` module, the `zstd` command, or `rpm2cpio`. gzip, xz and bzip2 work out of the box.
- Disk: about 3× the image tarball for the unpacked partitions, plus the debuginfo RPMs being processed. Each one is deleted after its `.debug` files are taken out, unless you pass `--keep-cache`.
- Network access to download.tizen.org, or a local mirror with the same layout (every URL argument also accepts a local path). Interrupted downloads resume from the cached `.part` file when the server supports HTTP Range, and every debuginfo RPM is checked against its repository checksum.

## Running it

1. **Check the toolchain first.** Before trusting a new image, find the Base snapshot it was built on (the Unified snapshot's `build.xml`, `base_id`) and confirm that Base's `llvm` build log passes `-DCLANG_DEFAULT_LINKER=lld`. Release numbers are not enough: builds with and without the flag have shared the same `22.1.8-x.y`. The `toolchain …` line in `summary.txt` reports this for every Base the tool reads.

2. **Fetch each image's metadata.** The image archive, its `.packages` file and the MIC `manifest.json` sit together in `images/standard/<profile>/`. `--package-list` restricts RPM ownership to the versions actually installed. `--image-manifest` supplies the partition mount points (rootfs, system-data, boot, ramdisks).

3. **Run once per image:**

```bash
snapshot=https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219
for profile in tizen-headed-armv7l tizen-headed-aarch64 tizen-headless-armv7l tizen-headless-aarch64 \
               tizen-boot-armv7l-rpi tizen-boot-aarch64-rpi; do
  image_id="${snapshot##*/}_$profile"
  image_dir="$snapshot/images/standard/$profile"
  mkdir -p "metadata/$profile"
  curl -fL "$image_dir/$image_id.packages" -o "metadata/$profile/packages"
  curl -fL "$image_dir/manifest.json"     -o "metadata/$profile/manifest.json"
  python3 lld_verify.py --snapshot "$snapshot" --expected-lld 22.1.8 \
    --image "$image_dir/$image_id.tar.gz" \
    --package-list "metadata/$profile/packages" \
    --image-manifest "metadata/$profile/manifest.json" \
    --out "out/$profile" --work "work/$profile" --jobs 4
done
```

   To combine images into one report, repeat `--image`, `--package-list` and `--image-manifest` in the same order. `--image` also accepts a local archive, a single partition `.img`, or an unpacked root directory (for example one copied off a board with `sdb pull`). Without `--snapshot` the tool still reads the shipped files, but owners, debuginfo and build logs aren't available.

4. **Read the results** in `out/<profile>/`:
   - `summary.txt` is short enough to copy from a terminal: partitions not scanned, the toolchain probe, totals by verdict (instances and unique files), the LLD share per image, and the `NOT-LLD`/`MIXED` source packages. `summary.json` has the same totals for scripts.
   - `packages.csv` has one row per source package: overall verdict, counts per verdict, hints, binary RPMs, and an example non-LLD path.
   - `files.csv` has one row per ELF file: verdict, evidence (including whether the debuginfo matched by build-id or debuglink CRC), linker line, owning RPM and source RPM, debuginfo RPM and path, build-id, debuglink and CRC, SHA256, and the full `.comment` strings.
   - `buildlog-evidence.csv` has the numbered build-log lines for each non-LLD or unknown package.

5. **Settle what's left.**
   - `NOT-LLD` and `MIXED`: the build-log lines usually show the cause. Typical causes are the toolchain default (no `-DCLANG_DEFAULT_LINKER=lld` in Base), a recipe that forces GCC, a build-system override (GN, Meson `LD=`, Rust, a hard-coded `g++`). Fix the toolchain or recipe, rebuild, and run the tool again.
   - `RELOCATABLE` (kernel modules): check the kernel build log for `LLVM=1` or `LD=ld.lld` and the `LD [M]` lines. The `kbuild` rows in `buildlog-evidence.csv` show them. On a running board, `/proc/version` names the kernel's linker.
   - `UNKNOWN`: if the `foreign-*` hints point to a prebuilt file, confirm by matching its SHA256 against a member of the source RPM. Otherwise rebuild the package and check the unstripped output or its final link line.
   - "Partitions not scanned": the tool warns and continues when a partition has no mount mapping or an unsupported format (for example F2FS). Treat its files as not covered.

## Options

| Option | Purpose |
|---|---|
| `--snapshot URL` | Snapshot root (repeatable). Its Base is added from `build.xml` unless you pass `--no-base`. |
| `--package-list FILE` | The image's `.packages` file, once per `--image`. |
| `--image-manifest FILE` | The image's MIC `manifest.json`, once per `--image`. |
| `--expected-lld 22.1.8` | Version that counts as the Tizen LLD. |
| `--target standard` | Repository target name under `repos/`. |
| `--jobs N` | Parallel downloads (default 6; 4 is gentler on a shared machine). |
| `--no-debuginfo` | Shipped files only. Fast, but leaves more `UNKNOWN`. |
| `--no-buildlogs` | Skip the build-log search and the toolchain probe. |
| `--log-max-mb N`, `--log-timeout S` | Per-log limits for the build-log search (default 8 MiB, 60 s). Hitting one adds a `truncated` row. Size-limited results are cached; time-limited ones are not, so a rerun can read further. |
| `--max-debug-rpm-mb N` | Skip very large debuginfo RPMs (for example browser engines). Their files stay `UNKNOWN`. |
| `--keep-cache` | Keep downloaded debuginfo RPMs for repeat runs. |

## Limits

- **The `NOT-LLD` rule is a deduction.** It relies on LLD always writing its linker line into the `.comment` of a non-relocatable output. A `.comment` that survives with compiler idents but no linker line therefore means another linker. It doesn't say which one. Usually it's GNU ld.bfd, and the build log or a `clang -###` probe in the build root confirms that.
- **Relocatable outputs never carry the marker**, so kernel modules always need their build log.
- **A file whose debuginfo isn't published** (packages without debuginfo, prebuilt payloads) stays `UNKNOWN` unless its shipped `.comment` survived.
- **The marker doesn't prove link options.** `Linker: LLD 22.1.8` says which linker ran, not whether ICF, RELR or `--gc-sections` were used.
- **Product images** (for example KantSU2E) work the same way when their repos follow the same `repos/<target>/{packages,debug}` layout. Otherwise, pass an unpacked root directory and get debuginfo through the product's own repos.

## Self-test

`selftest/make_fixture.py` builds a small fake image and snapshot from real LLD, bfd, gold and `ld -r` outputs: stripped files, debuginfo RPMs (gzip and xz payloads, build-id symlinks before or after their target), two libraries without a build-id that are matched only by debuglink (one with a correct debug file, one with an altered one that must be rejected), a second partition mounted at `/opt`, a Base snapshot linked from `build.xml`, and build logs.

```bash
bash selftest/run.sh "$PWD/fixture-work" "$PWD/fixture-out"
```

Expected totals: 3 `LLD`, 1 `LLD-OTHER`, 2 `NOT-LLD`, 1 `GOLD`, 1 `RELOCATABLE`, 2 `UNKNOWN`. Set `PYTHON=python3.8` (or another interpreter) to test that version. The self-test needs `clang`, `gcc`, `ld.lld`, `ld.gold`, `readelf`, `strip`, `objcopy` and `mke2fs`.

`selftest/compare_scan.py BEFORE/files.csv AFTER/files.csv diff.csv` compares two scans of the same image field by field (verdict, evidence, owner). Use it after changing the tool to prove that verdicts didn't move.
