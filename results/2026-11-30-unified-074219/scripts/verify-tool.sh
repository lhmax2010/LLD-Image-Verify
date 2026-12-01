#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"
sha256sum -c evidence/tool-files.sha256
mkdir -p "$root/scratch"
fixture=$(mktemp -d "$root/scratch/patch-chain.XXXXXXXX")
cp tool/lld-verify/lld_verify.py "$fixture/"
total=0
for change in tool/patches/*.patch; do
    patch --batch -p1 -d "$fixture" < "$change"
    ((total+=1))
done
cmp "$fixture/lld_verify.py" tool/patched/lld_verify.py
printf 'Original plus %d numbered patches is byte-identical to the scanner.\n' "$total"
