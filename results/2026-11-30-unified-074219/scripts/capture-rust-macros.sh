#!/usr/bin/env bash
set -euo pipefail
run=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
scratch=${AUDIT_SCRATCH:-/tmp/tizen-074219-image-audit}
out="$run/evidence/rust"
mkdir -p "$out" "$scratch/rust"
repo=https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219/repos/standard/packages
for arch in aarch64 armv7l; do
    name="rust-1.90.0-1.$arch.rpm"
    rpm="$scratch/rust/$name"
    curl --fail --silent --show-error --location --retry 2 --connect-timeout 15 \
        --max-time 360 -o "$rpm" "$repo/$arch/$name"
    sha256sum "$rpm" > "$out/$arch-rpm-sha256.txt"
    rpm -qp --nosignature --qf '%{NAME} %{VERSION}-%{RELEASE}.%{ARCH} %{VCS}\n' \
        "$rpm" > "$out/$arch-rpm-vcs.txt"
    rpm2cpio "$rpm" | cpio -i --to-stdout --quiet './etc/rpm/macros.rust-toolset' \
        > "$out/$arch-macros.rust-toolset"
    test -s "$out/$arch-macros.rust-toolset"
done
