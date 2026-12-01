#!/usr/bin/env bash
set -euo pipefail
tool=$(cd -- "$(dirname -- "$0")/.." && pwd)
python=${PYTHON:-python3}
work=${1:?fixture working directory}
out=${2:?output directory}
mkdir -p "$out"
"$python" --version
clang --version | sed -n '1p'
ld.lld --version
"$python" "$tool/selftest/make_fixture.py" "$work"
"$python" "$tool/lld_verify.py" --jobs 4 --keep-cache \
    --image "$work/test-image_tizen-headed-armv7l.tar.gz" \
    --snapshot "$work/snap/tizen-unified-toolchain_1" --out "$out" --work "$work/scan"
"$python" - "$out/files.csv" <<'PY'
from collections import Counter
import csv
import platform
import sys

with open(sys.argv[1], newline="") as stream:
    files = {row["path"]: row for row in csv.DictReader(stream)}
expected = {"LLD": 3, "LLD-OTHER": 1, "NOT-LLD": 2, "GOLD": 1, "RELOCATABLE": 1, "UNKNOWN": 2}
observed = Counter(row["verdict"] for row in files.values())
assert observed == expected, observed
good = files["/usr/lib/libdebuglink-good.so"]
bad = files["/usr/lib/libdebuglink-bad.so"]
assert good["build_id"] == bad["build_id"] == ""
assert good["comments"] == bad["comments"] == ""
assert good["verdict"] == "LLD" and good["evidence"] == "debuginfo .comment (debuglink CRC)"
assert good["debug_path"] == "/usr/lib/debug/usr/lib/libdebuglink-good.so.debug"
assert good["debug_rpm"].endswith("." + platform.machine() + ".rpm")
assert good["debug_crc"] and bad["debug_crc"]
assert bad["verdict"] == "UNKNOWN" and bad["evidence"] == "no verified debuginfo match"
assert not bad["debug_rpm"]
print(good["path"], good["verdict"], good["evidence"], good["debug_rpm"])
print(bad["path"], bad["verdict"], bad["evidence"])
print("Self-test passed all 10 fixtures:", dict(observed))
PY
