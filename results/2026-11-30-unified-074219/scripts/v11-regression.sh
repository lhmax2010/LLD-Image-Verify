#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"
profile=tizen-headed-armv7l
snapshot=tizen-unified-toolchain_20261130.074219
unified="https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/$snapshot"
base=https://download.tizen.org/snapshots/TIZEN/Tizen/Tizen-Base-Toolchain/tizen-base-toolchain_20261127.134540
output=evidence/v11-regression
baseline="out/$profile/files.csv"
mkdir -p "$output"
export PATH="$root/scratch/host/usr/bin:$PATH"
cmd=(python3 tool/v1.1/lld_verify.py --snapshot "$unified" --snapshot "$base" --no-base
    --expected-lld 22.1.8 --jobs 4 --keep-cache --work scratch/work --out "$output"
    --image "scratch/archives/${snapshot}_$profile.tar.gz"
    --image-manifest "evidence/new/$profile/manifest.json"
    --package-list "evidence/new/$profile/packages")
printf '%q ' "${cmd[@]}" > "$output/command.txt"
printf '\n' >> "$output/command.txt"
sha256sum tool/v1.1/lld_verify.py > "$output/tool.sha256"
"${cmd[@]}" > "$output/run.log" 2>&1
sha256sum -c "$output/tool.sha256"
sha256sum "$baseline" "$output/files.csv" > "$output/files.sha256"
python3 tool/v1.1/selftest/compare_scan.py "$baseline" "$output/files.csv" \
    "$output/regression-diff.csv" --expected-rows 3200 | tee "$output/regression-summary.txt"
