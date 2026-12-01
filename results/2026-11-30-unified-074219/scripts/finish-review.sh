#!/usr/bin/env bash
set -euo pipefail
run=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$run"
export AUDIT_SCRATCH="$run/scratch"
export TMPDIR="$AUDIT_SCRATCH/tmp"
mkdir -p "$TMPDIR"
small=(systemd-run --user --scope --quiet -p CPUQuota=50% -p CPUWeight=10
    -p MemoryMax=1G -p MemorySwapMax=0 nice -n 15 ionice -c 3)
if [[ ! -s out/combined/files.csv ]]; then
    bash scripts/run-images.sh combined tizen-headed-armv7l tizen-headed-aarch64       tizen-headless-armv7l tizen-headless-aarch64 tizen-boot-armv7l-rpi tizen-boot-aarch64-rpi
fi
"${small[@]}" python3 scripts/calibrate-archive.py calibration/archived-elf-results.tsv.gz     calibration/earlier-evidence.csv.gz calibration
"${small[@]}" python3 scripts/summarize-results.py > evidence/combined-summary.log
"${small[@]}" python3 scripts/fetch-exception-specs.py "$AUDIT_SCRATCH/specs" > evidence/specs/run.log 2>&1
"${small[@]}" python3 scripts/review-exceptions.py
"${small[@]}" python3 scripts/finalize-review.py
archive="$run/review-2026-11-30.tar.gz"
"${small[@]}" bash -euo pipefail -c '
    tar --sort=name --exclude=__pycache__ --exclude="*.pyc" --exclude=evidence/review-archive-checksum.txt \
        -cf - REPORT.md REPLAY.md out calibration board scripts tool evidence |
        gzip -1 > "$1.part"
    tar -tzf "$1.part" > review-archive-members.txt
    for name in tizen-headed-armv7l tizen-headed-aarch64 tizen-headless-armv7l tizen-headless-aarch64 tizen-boot-armv7l-rpi tizen-boot-aarch64-rpi combined; do
        grep -Fxq "out/$name/files.csv" review-archive-members.txt
    done
    mv "$1.part" "$1"
    stat -c "%n %s bytes" "$1"
    sha256sum "$1"
' bash "$archive" | tee evidence/review-archive-checksum.txt
