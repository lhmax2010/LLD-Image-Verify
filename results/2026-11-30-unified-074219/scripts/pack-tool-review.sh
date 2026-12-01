#!/usr/bin/env bash
set -euo pipefail
run=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$run"

archive=tool-review.tar.gz
part="$archive.part"
diffs=tool/patches-against-v1.0
mkdir -p "$run/scratch" "$diffs"
work=$(mktemp -d "$run/scratch/tool-review.XXXXXXXX")
trap 'rm -f -- "$part" "$work/lld_verify.py" "$work/replayed.py"; rmdir -- "$work"' EXIT
original=tool/lld-verify/lld_verify.py
sha256sum -c evidence/tool-files.sha256 > "$diffs/validation.txt"
cp -- "$original" "$work/lld_verify.py"
for change in tool/patches/*.patch; do
    patch --batch --quiet -p1 -d "$work" < "$change"
    name=$(basename -- "$change")
    diff_status=0
    diff -u --label a/lld_verify.py --label b/lld_verify.py "$original" "$work/lld_verify.py" \
        > "$diffs/$name" || diff_status=$?
    test "$diff_status" -eq 1
    cp -- "$original" "$work/replayed.py"
    patch --batch --quiet "$work/replayed.py" < "$diffs/$name"
    cmp -- "$work/lld_verify.py" "$work/replayed.py"
    sha256sum "$work/lld_verify.py" | awk -v checkpoint="$name" '{print checkpoint, $1}' \
        >> "$diffs/validation.txt"
done
cmp -- "$work/lld_verify.py" tool/patched/lld_verify.py

python3 - <<'PY' > "$diffs/self-test-validation.txt"
from collections import Counter
import csv
from pathlib import Path

expected = {"LLD": 2, "LLD-OTHER": 1, "NOT-LLD": 2, "GOLD": 1, "RELOCATABLE": 1, "UNKNOWN": 1}
folders = ["selftest-original", *(f"selftest-{n:02}" for n in range(1, 8))]
for folder in folders:
    path = Path("evidence") / folder
    with (path / "files.csv").open(newline="") as stream:
        observed = Counter(row["verdict"] for row in csv.DictReader(stream))
    assert observed == expected, (path, observed)
    status = ", ".join(f"{key} {count}" for key, count in expected.items())
    print(f"{folder}: 8/8 fixture verdicts verified ({status})")
PY

tar --sort=name --exclude=__pycache__ --exclude='*.pyc' -cf - \
    tool/CHANGES.md tool/patched/lld_verify.py tool/lld-verify tool/patches "$diffs" \
    evidence/selftest-original evidence/selftest-0[1-7] evidence/debug-layout \
    evidence/tool-files.sha256 evidence/tool-patch-replay.txt scripts/selftest.sh \
    evidence/real-original-headed-armv7l/run.log out/tizen-headed-armv7l/run.log \
    evidence/uncapped-buildlog-attempt.log calibration/archive-agreement.csv \
    scripts/capture-debug-layout.py scripts/pack-tool-review.sh | gzip -1 > "$part"
tar -tzf "$part" > tool-review-members.txt
test "$(grep -c '^tool/patches-against-v1\.0/.*\.patch$' tool-review-members.txt)" -eq 7
grep -Fxq 'tool/patched/lld_verify.py' tool-review-members.txt
mv -- "$part" "$archive"
{
    stat -c '%n %s bytes' "$archive"
    sha256sum "$archive"
} | tee tool-review-checksum.txt
