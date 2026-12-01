#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"
archive=tool-review-v1.1.tar.gz
part="$archive.part"
members=tool-review-v1.1-members.txt
replay=$(mktemp -d "$root/scratch/v11-patch-review.XXXXXXXX")
trap 'rm -f -- "$part"; rm -r -- "$replay"' EXIT

mkdir -p "$replay/selftest" evidence/v11-validation
cp -- tool/patched/lld_verify.py "$replay/"
cp -- tool/lld-verify/README.md "$replay/"
cp -- tool/lld-verify/selftest/make_fixture.py "$replay/selftest/"
for change in tool/v1.1-patches/*.patch; do
    patch --batch --forward -d "$replay" -p1 < "$change"
done > evidence/v11-validation/patch-replay.log
diff -r --exclude=__pycache__ "$replay" tool/v1.1
test "$(ls tool/v1.1-patches/*.patch | wc -l)" -eq 7
sha256sum "$replay/lld_verify.py" tool/v1.1/lld_verify.py >> evidence/v11-validation/patch-replay.log

grep -Fxq 'Row diff count: 0' evidence/v11-regression/regression-summary.txt
grep -Fxq 'v1.1 rows: 3200' evidence/v11-regression/regression-summary.txt
sha256sum -c evidence/v11-regression/tool.sha256
grep -q '^Self-test passed all 10 fixtures:' evidence/v11-selftest/run.log
grep -q '^Self-test passed all 10 fixtures:' evidence/v11-selftest-py38/run.log
grep -Fq '20261130.133648 ld.lld' evidence/base-series/armv7l-driver-run.log
grep -Fq '20261127.122133 ld.lld' evidence/base-series/armv7l-driver-run.log
grep -q '^## Base LLVM revision by snapshot' REPORT.md

tar --sort=name --exclude=__pycache__ --exclude='*.pyc' -cf - \
    REPORT.md REPLAY.md tool/patched/lld_verify.py tool/lld-verify/README.md tool/lld-verify/selftest \
    tool/v1.1 tool/v1.1-patches \
    evidence/v11-validation evidence/v11-selftest evidence/v11-selftest-py38 \
    evidence/v11-regression evidence/base-series evidence/base-driver/armv7l-driver.txt \
    evidence/new/tizen-headed-armv7l/manifest.json evidence/new/tizen-headed-armv7l/packages \
    evidence/new/tizen-headed-armv7l/SHA256SUMS evidence/new/tizen-headed-armv7l/tar-url.txt \
    evidence/new/tizen-headed-armv7l/verify-tar.log \
    out/tizen-headed-armv7l/files.csv scripts/v11-regression.sh scripts/v11-functional-checks.py \
    scripts/audit-base-series.py scripts/probe-base-series-arm.py scripts/render-base-series.py \
    scripts/pack-v11-review.sh | gzip -1 > "$part"
tar -tzf "$part" > "$members"
for member in REPORT.md tool/v1.1/lld_verify.py tool/v1.1/README.md \
        evidence/v11-regression/regression-diff.csv evidence/v11-selftest-py38/files.csv \
        evidence/base-series/base-llvm-by-snapshot.csv; do
    grep -Fxq "$member" "$members"
done
mv -- "$part" "$archive"
{
    stat -c '%n %s bytes' "$archive" REPORT.md
    sha256sum "$archive" REPORT.md
} | tee tool-review-v1.1-checksums.txt
