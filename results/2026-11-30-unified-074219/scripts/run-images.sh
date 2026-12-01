#!/usr/bin/env bash
set -euo pipefail
run=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
scratch=${AUDIT_SCRATCH:-$run/scratch}
mkdir -p "$scratch"
scratch=$(realpath "$scratch")
[[ $scratch == "$run/"* ]] || { echo 'Scratch must be inside this audit workspace' >&2; exit 1; }
source_set=${AUDIT_SOURCE_SET:-new}
catalog="$run/evidence/$source_set"
tool="$run/tool/patched/lld_verify.py"
out="$run/out"
if [[ $source_set == old ]]; then
    out="$run/calibration/out"
fi
mkdir -p "$scratch/archives" "$scratch/tmp" "$out"
export TMPDIR="$scratch/tmp"
export PATH="$scratch/host/usr/bin:$PATH"
if (( $# == 0 )); then
    set -- tizen-headed-armv7l tizen-headed-aarch64 \
        tizen-headless-armv7l tizen-headless-aarch64 \
        tizen-boot-armv7l-rpi tizen-boot-aarch64-rpi
fi

lock="$scratch/image-audit.lock"
exec 9>"$lock"
flock -n 9 || { echo "Another image audit is active in $scratch" >&2; exit 1; }
if (( $(df -B1 --output=avail "$scratch" | tail -1) < 20 * 1024 ** 3 )); then
    echo 'At least 20 GiB of scratch space is needed' >&2
    exit 1
fi

if [[ $1 == combined ]]; then
    shift
    named_run=combined
else
    named_run=
fi
root=$(dirname "$(dirname "$(dirname "$(cat "$catalog/$1/tar-url.txt")")")")/
root=${root%/images/}
base=$(python3 - "$catalog/build.xml" <<'PY'
import sys
from urllib.parse import urljoin
from xml.etree import ElementTree
node = ElementTree.parse(sys.argv[1]).find("base_id")
base = urljoin(node.get("url"), node.text)
print(base.replace("http://", "https://", 1))
PY
)
shared=(--snapshot "$root" --snapshot "$base" --no-base --expected-lld 22.1.8
    --jobs 4 --keep-cache --work "$scratch/work")
bounded=(systemd-run --user --scope --quiet -p MemoryHigh=2G -p MemoryMax=3G -p MemorySwapMax=0
    -p CPUQuota=100% -p CPUWeight=10 -p TasksMax=32 timeout -k 15 5400 nice -n 15 ionice -c 3)

download() {
    local catalog_dir=$1 url basename digest
    url=$(cat "$catalog_dir/tar-url.txt")
    basename=${url##*/}
    digest=$(awk -v n="$basename" '$2==n {print $1}' "$catalog_dir/SHA256SUMS")
    [[ $digest =~ ^[a-f0-9]{64}$ ]]
    if [[ ! -f "$scratch/archives/$basename" ]]; then
        "${bounded[@]}" python3 "$run/scripts/download-image.py" "$url" "$scratch/archives/$basename" "$digest" \
            > "$catalog_dir/download.log" 2>&1
    fi
    (cd "$scratch/archives"
        awk -v n="$basename" '$2==n' "$catalog_dir/SHA256SUMS" | "${bounded[@]}" sha256sum -c
    ) > "$catalog_dir/verify-tar.log"
}

scan() {
    local run_name=$1
    shift
    local results="$out/$run_name"
    mkdir -p "$results"
    printf '%q ' "${bounded[@]}" python3 "$tool" "${shared[@]}" --out "$results" "$@" > "$results/command.txt"
    printf '\n' >> "$results/command.txt"
    "${bounded[@]}" python3 "$tool" "${shared[@]}" --out "$results" "$@" > "$results/run.log" 2>&1
}

args=()
for image; do
    d="$catalog/$image"
    download "$d"
    image_url=$(cat "$d/tar-url.txt")
    input=(--image "$scratch/archives/${image_url##*/}"
           --image-manifest "$d/manifest.json" --package-list "$d/packages")
    if [[ -n $named_run ]]; then
        args+=("${input[@]}")
    else
        scan "$image" "${input[@]}"
    fi
done
if [[ -n $named_run ]]; then
    scan "$named_run" "${args[@]}"
fi
