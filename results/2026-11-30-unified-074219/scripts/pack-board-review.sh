#!/usr/bin/env bash
set -euo pipefail
run=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$run"

variant=${1:-board}
[[ "$variant" == board || "$variant" == revised ]]
archive="review-2026-11-30-$variant.tar.gz"
members="$variant-review-members.txt"
part="$archive.part"
trap 'rm -f -- "$part"' EXIT
tar --sort=name --exclude=__pycache__ --exclude='*.pyc' \
    -cf - REPORT.md REPLAY.md out calibration board scripts tool evidence | gzip -1 > "$part"
tar -tzf "$part" > "$members"
for profile in tizen-headed-armv7l tizen-headed-aarch64 tizen-headless-armv7l tizen-headless-aarch64 \
    tizen-boot-armv7l-rpi tizen-boot-aarch64-rpi combined; do
    grep -Fxq "out/$profile/files.csv" "$members"
done
for entry in board/summary.json board/identity.txt board/elf-comparison.csv board/loaded-modules.csv \
    board/runtime-outside-lld.csv board/smoke-lines.csv scripts/analyze-board.py; do
    grep -Fxq "$entry" "$members"
done
if [[ "$variant" == revised ]]; then
    for entry in out/source-package-transition.csv out/file-comparison.csv out/exception-evidence-reviewed.csv \
        evidence/default-linker/log-review.jsonl evidence/llvm-default/gerrit-362074.json \
        tool/patches-against-v1.0/07-resumable-large-debug-download.patch; do
        grep -Fxq "$entry" "$members"
    done
fi
mv -- "$part" "$archive"
{
    stat -c '%n %s bytes' "$archive"
    sha256sum "$archive"
} | tee "$variant-review-checksum.txt"
