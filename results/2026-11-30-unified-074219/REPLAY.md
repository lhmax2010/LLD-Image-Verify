# Replay commands

## Released verifier v1.1.1

Run from `results/2026-11-30-unified-074219` in the repository. The release's README lists the host dependencies. Image downloads, fixture work and transient files below stay in the result's ignored `scratch/` directory. This regression uses the bundled per-image baseline and re-downloads the published image if necessary. [Verifier README](../../tool/lld-verify/README.md)

```bash
bounded=../../scripts/run-unified-bounded.sh
tool=../../tool/lld-verify
mkdir -p scratch/tmp
export TMPDIR="$PWD/scratch/tmp"
for version in python3.8 python3.12; do
  PYTHON="$version" bash "$bounded" bash "$tool/selftest/run.sh" \
    "scratch/v111-$version-work" "scratch/v111-$version-out"
done

snapshot=https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219
base=https://download.tizen.org/snapshots/TIZEN/Tizen/Tizen-Base-Toolchain/tizen-base-toolchain_20261127.134540
profile=tizen-headed-armv7l
image="$snapshot/images/standard/$profile/${snapshot##*/}_$profile.tar.gz"
bash "$bounded" python3.12 "$tool/lld_verify.py" --snapshot "$snapshot" --snapshot "$base" \
  --no-base --expected-lld 22.1.8 --jobs 4 --keep-cache --image "$image" \
  --package-list "evidence/new/$profile/packages" \
  --image-manifest "evidence/new/$profile/manifest.json" \
  --work scratch/v111-regression-work --out scratch/v111-regression

python3.12 "$tool/selftest/compare_scan.py" "out/$profile/files.csv" \
  scratch/v111-regression/files.csv scratch/v111-regression/diff.csv --expected-rows 3200
```

The remaining sections document the original review workspace and tool versions used to capture and classify the published results.

Run from this result directory. The public mirror must still carry the snapshots. The resumed image scan uses four workers, an aggregate CPU quota of one logical CPU, a 2 GiB memory pressure threshold, a 3 GiB hard ceiling, no additional swap, idle I/O priority and one image at a time. It requires at least 20 GiB of free scratch space. Image data, compressed debuginfo and transient files use the workspace scratch directory.

```bash
cd /home/linhao/lss/LLD_Image_Check/results/2026-11-30-unified-074219-lld-verification
export AUDIT_SCRATCH="$PWD/scratch"
qb=1243921
new=https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219
base=https://download.tizen.org/snapshots/TIZEN/Tizen/Tizen-Base-Toolchain/tizen-base-toolchain_20261127.134540

python3 evidence/fetch-qb.py "$qb" 1243925
python3 scripts/fetch-catalog.py "$new" evidence/new

sha256sum -c evidence/tool-files.sha256
bash scripts/verify-tool.sh
bash scripts/selftest.sh tool/lld-verify/lld_verify.py evidence/selftest-original-replay
bash scripts/selftest.sh tool/patched/lld_verify.py evidence/selftest-patched-replay

# With mcopy on PATH, or unpack the Ubuntu mtools package into $AUDIT_SCRATCH/host.
bash scripts/run-images.sh tizen-headed-aarch64 tizen-headless-armv7l \
  tizen-headless-aarch64 tizen-boot-armv7l-rpi tizen-boot-aarch64-rpi tizen-headed-armv7l
bash scripts/run-images.sh combined tizen-headed-armv7l tizen-headed-aarch64 \
  tizen-headless-armv7l tizen-headless-aarch64 tizen-boot-armv7l-rpi tizen-boot-aarch64-rpi

python3 scripts/calibrate-archive.py calibration/archived-elf-results.tsv.gz \
  calibration/earlier-evidence.csv.gz calibration
python3 scripts/summarize-results.py
AUDIT_MAX_SRPM_MIB=384 python3 scripts/fetch-exception-specs.py "$AUDIT_SCRATCH/specs"
python3 scripts/review-exceptions.py
python3 scripts/finalize-review.py

python3 scripts/capture-toolchain-logs.py evidence/targeted-logs
python3 scripts/probe-base-drivers.py "$base" "$AUDIT_SCRATCH/base-driver" evidence/base-driver
python3 scripts/check-accel-headers.py "$base/repos/standard/packages/" \
  "$AUDIT_SCRATCH/base-driver/primary.xml.gz" \
  /home/linhao/lss/LLD_Image_Check/results/2026-11-25-linker-evidence/cache/clang-accel evidence/accelerator
python3 scripts/probe-accelerator-driver.py "$AUDIT_SCRATCH/accelerator" "$AUDIT_SCRATCH/base-driver"
bash scripts/capture-rust-macros.sh
bash scripts/capture-toybox-lines.sh evidence/targeted-logs
bash scripts/capture-extra-modules.sh evidence/targeted-logs

# After the six individual runs, make or refresh the review bundle.
AUDIT_MAX_SRPM_MIB=384 bash scripts/finish-review.sh
```

The self-test requires host `clang`, `gcc`, `ld.lld`, `ld.gold`, `binutils` and `mke2fs`. For the recorded run the host Clang wrapper uses the Tizen 22.1.8 compiler extracted during the keyutils verification. Set `AUDIT_TIZEN_HOST_TOOLS` to the path to that toolchain's `usr` if the workstation has no host Clang. The scan uses `debugfs`, `unmkinitramfs` and `mcopy`; the RPM and driver checks use `rpm`, `rpm2cpio`, `cpio`, and QEMU user mode.

Use an already authenticated QuickBuild session for the authenticated capture. The public mirror receipts are available without it. The archived evidence replay is a fallback while the old original image archives are unavailable.

## Raspberry Pi

Run from the same result directory with the verified ARMv7l inventories already present. Use the existing board account. The shell captures are read-only and the process collector is sent through a pipe. The board uses `nice -n 15` for traversal and hashing. The local analyzer and archive use a single bounded host scope.

```bash
serial=192.168.108.25:26101
bounded=../../LLD-Image-Verify/scripts/run-unified-bounded.sh
sdb connect "$serial" > board/sdb-connect.txt 2>&1
sdb devices > board/sdb-devices.txt 2>&1
bash scripts/capture-board.sh "$serial" identity

# Stop after the identity and comparison checks if the board reports another build.
grep -F 'BUILD_ID=tizen-unified-toolchain_20261130.074219_tizen-headed-armv7l' board/identity.txt
bash scripts/capture-board.sh "$serial" elf
bash scripts/capture-board.sh "$serial" access
bash scripts/capture-board.sh "$serial" runtime
bash "$bounded" python3 scripts/analyze-board.py
bash "$bounded" bash scripts/pack-board-review.sh
```

The first helper-transfer attempt and its cleanup diagnostics are preserved in `board/helper-*.txt`. Replaying these commands needs no transfer. The archive is written beside the earlier static-only archive and its size and SHA256 are written to `board-review-checksum.txt`.

## Report and tool review revision

Use the saved image and board captures. The full-log sweep uses four connections within the bounded CPU, memory and I/O scope. It writes numbered evidence and HTTP, length and SHA256 receipts. The analyzer can replay from these receipts offline. The debug-layout check reads the original cached repo metadata, one RPM and the extracted headed ARMv7l image.

```bash
bounded=../../LLD-Image-Verify/scripts/run-unified-bounded.sh
bash "$bounded" python3 scripts/capture-debug-layout.py
bash "$bounded" python3 scripts/audit-default-linker.py
bash "$bounded" python3 scripts/audit-default-linker.py --classify
bash "$bounded" bash scripts/pack-tool-review.sh
bash "$bounded" bash scripts/pack-board-review.sh revised
```

The revised pack includes the saved `REPORT.md`. The original `finalize-review.py` rendering above reproduces the first report's generated table block. The revised packer uses the edited report and the reviewed CSVs.

## v1.1 and Base lineage review

Use the verified images, RPM cache and ARMv7l inventories already in the workspace. The regression reuses those inputs and compares verdict, evidence and RPM owner by image, partition, path and SHA256. Each v1.1 patch applies to the previous patch, starting from `tool/patched/lld_verify.py` and the original README and fixture scaffold.

```bash
bounded=../../LLD-Image-Verify/scripts/run-unified-bounded.sh
bash "$bounded" bash tool/v1.1/selftest/run.sh scratch/v11-fixture evidence/v11-selftest
PYTHON=python3.8 bash "$bounded" bash tool/v1.1/selftest/run.sh \
  scratch/v11-fixture-py38 evidence/v11-selftest-py38
bash "$bounded" python3 scripts/v11-functional-checks.py
bash "$bounded" ionice -c 2 -n 7 bash scripts/v11-regression.sh
bash "$bounded" python3 scripts/audit-base-series.py
bash "$bounded" python3 scripts/probe-base-series-arm.py \
  "$(command -v qemu-arm)" 20261130.133648 20261127.122133
bash "$bounded" python3 scripts/render-base-series.py
bash "$bounded" bash scripts/pack-v11-review.sh
```

The capture used a workspace-local CPython 3.8.20 and extracted Ubuntu Clang, LLD and QEMU packages. Adjust the interpreter or QEMU path if those commands are absent from the host PATH. Gerrit's authenticated SSH `gerrit query --format=JSON --current-patch-set --comments 362074` supplied the exact merge-event timestamp.
