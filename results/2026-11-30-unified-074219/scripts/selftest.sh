#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
tool=${1:?path to lld_verify.py}
out=${2:?output directory}
mkdir -p "$out"
if [[ -n ${AUDIT_TIZEN_HOST_TOOLS:-} ]]; then
    export PATH="$root/evidence/host-tools:$AUDIT_TIZEN_HOST_TOOLS/bin:$PATH"
    export LD_LIBRARY_PATH="$AUDIT_TIZEN_HOST_TOOLS/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
fixture=$(mktemp -d)
trap 'rm -rf -- "$fixture"' EXIT
python3 "$root/tool/lld-verify/selftest/make_fixture.py" "$fixture/input"
python3 "$tool" --expected-lld 22.1.8 --jobs 4 \
  --image "$fixture/input/test-image_tizen-headed-armv7l.tar.gz" \
  --snapshot "$fixture/input/snap/tizen-unified-toolchain_1" --out "$out" --work "$fixture/work"
python3 - "$out/files.csv" <<'PY'
from collections import Counter
import csv, sys
with open(sys.argv[1]) as source:
    counts = Counter(row["verdict"] for row in csv.DictReader(source))
expected = {"LLD": 2, "LLD-OTHER": 1, "NOT-LLD": 2, "GOLD": 1, "RELOCATABLE": 1, "UNKNOWN": 1}
assert counts == expected, (counts, expected)
print("Self-test verdicts match all eight expected files.")
PY
