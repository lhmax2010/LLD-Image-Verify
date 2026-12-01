#!/usr/bin/env bash
set -euo pipefail
out=${1:?evidence directory}
mkdir -p "$out"
base=https://download.tizen.org/snapshots/TIZEN/Tizen/Tizen-Base-Toolchain/tizen-base-toolchain_20261127.134540
for arch in armv7l aarch64; do
  url="$base/builddata/buildlogs/standard/$arch/succeeded/toybox.buildlog.txt"
  raw="$out/base-$arch-toybox.full"
  if [[ ! -s $raw ]]; then
      curl -fsSL --max-time 40 "$url" -o "$raw.part"
      mv "$raw.part" "$raw"
  fi
  {
    printf '%s\n' "$url"
    sha256sum "$raw"
    rg -n 'export (CC|CXX|LD|LDFLAGS)=|(^|[^[:alpha:]])clang(-accel)?[^[:space:]]*-[0-9]+\.[0-9]+|\+ LDFLAGS=|^.*scripts/make\.sh|^.*\bstrip .*\.comment|\btoybox_unstripped\b|[[:space:]]-fuse-ld=|(^|[[:space:]])LD=|[[:space:]]-o[[:space:]]+.*toybox' "$raw"
    rg -n -m 8 'already stripped' "$raw" || true
  } > "$out/base-$arch-toybox.txt"
done
