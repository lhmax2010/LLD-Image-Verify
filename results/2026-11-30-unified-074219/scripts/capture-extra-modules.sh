#!/usr/bin/env bash
set -euo pipefail
out=${1:?evidence directory}
mkdir -p "$out"
unified=https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219
for arch in armv7l aarch64; do
  url="$unified/builddata/buildlogs/standard/$arch/succeeded/linux-tizen-modules.buildlog.txt"
  raw="$out/unified-$arch-linux-tizen-modules.full"
  curl -fsSL --max-time 40 "$url" -o "$raw.part"
  mv "$raw.part" "$raw"
  {
    printf '%s\n' "$url"
    sha256sum "$raw"
    rg -n 'export (LLVM|CC|LD|CROSS_COMPILE)=|[[:space:]](LLVM|CC|LD|CROSS_COMPILE)=|Entering directory|Leaving directory|LD \[M\].*\.ko|kernel-devel.*rpi4|KERNEL.*rpi4' "$raw"
  } > "$out/unified-$arch-linux-tizen-modules.txt"
done
