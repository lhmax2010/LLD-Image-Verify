#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
serial=192.168.108.13:26101
evidence="$root/evidence${BOARD_EVIDENCE_SUFFIX:-}"
mkdir -p "$evidence" "$root/scratch"
remote=(sdb -s "$serial")

grep -Fxq 'BUILD_ID=tizen-unified-toolchain_20261201.085118_tizen-headed-armv7l' "$root/evidence/identity.txt"
exec 9>"$root/scratch/board-capture.lock"
flock -n 9
run() { timeout -k 3 20 "${remote[@]}" "$@"; }

identity() {
    local out=$1 n
    for n in {1..8}; do
        if run shell 'whoami; id; printf "UID="; id -u; printf "BOOT_ID="; cat /proc/sys/kernel/random/boot_id' |
            tr -d '\r' > "$out" && grep -Eq '^UID=[0-9]+$' "$out"; then
            return 0
        fi
        sleep 1
    done
    return 1
}

tmp_state() {
    run shell 'for d in /tmp/lld-board.*; do [ -e "$d" ] && printf "%s\n" "$d"; done; printf "TMP_ENUM_END\n"' | tr -d '\r'
}

cleanup() {
    local status=$?
    trap - EXIT
    set +e
    tmp_state > "$evidence/tmp-after.txt" 2>&1
    diff -u "$evidence/tmp-before.txt" "$evidence/tmp-after.txt" > "$evidence/tmp-diff.txt" 2>&1
    local temp_diff=$?
    run root off > "$evidence/sdb-root-off.txt" 2>&1
    local root_off_status=$?
    identity "$evidence/after-root-off.txt"
    local id_status=$?
    {
        printf 'stream_only_no_board_helper_created=1\n'
        printf 'tmp_state_diff_status=%s\n' "$temp_diff"
        printf 'sdb_root_off_status=%s\n' "$root_off_status"
        printf 'post_root_identity_status=%s\n' "$id_status"
    } > "$evidence/cleanup-status.txt"
    if ! grep -Eq '^UID=[1-9][0-9]*$' "$evidence/after-root-off.txt"; then
        printf '%s\n' 'Could not confirm a non-root identity after sdb root off.' >&2
        exit 1
    fi
    printf '%s\n' 'SDB root off verified.'
    exit "$status"
}

stream() {
    local mode=$1 seconds=$2 collector=${3:-collect-board.sh} raw out
    raw="$root/scratch/$mode.raw"
    out="$evidence/$mode.txt"
    {
        printf 'base64 -d <<\x27LLD_PAYLOAD\x27 | nice -n 15 ionice -c 3 /usr/bin/bash -s -- %s\n' "$mode"
        base64 "$root/scripts/$collector"
        printf '%s\n' LLD_PAYLOAD exit
    } | timeout -k 4 "$seconds" "${remote[@]}" shell 'sh -s' > "$raw" 2>&1
    tr -d '\r' < "$raw" | awk -v name="$mode" '
        $0=="BOARD_STREAM_BEGIN\t"name {active=1}
        active {print}
        $0=="BOARD_STREAM_END\t"name && active {success=1;active=0}
        END {exit !success}
    ' > "$out"
    printf 'Captured %s (%s lines)\n' "$mode" "$(wc -l < "$out")"
}

run shell 'cat /etc/tizen-release' | tr -d '\r' > "$evidence/pre-root-build-id.txt"
grep -Fxq 'BUILD_ID=tizen-unified-toolchain_20261201.085118_tizen-headed-armv7l' "$evidence/pre-root-build-id.txt"
identity "$evidence/before-root-on.txt"
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
run root on > "$evidence/sdb-root-on.txt" 2>&1
identity "$evidence/after-root-on.txt"
grep -Fxq 'UID=0' "$evidence/after-root-on.txt"
tmp_state > "$evidence/tmp-before.txt"
if (( $# == 0 )); then set -- core inventory runtime smoke; fi
for mode; do
    case "$mode" in
        core) stream core 100 ;;
        inventory) stream inventory 1200 ;;
        runtime) stream runtime 420 ;;
        smoke) stream smoke 180 ;;
        followup) stream followup 90 collect-unit-followup.sh ;;
        followup-details) stream followup-details 90 collect-unit-followup.sh ;;
        followup-context) stream followup-context 60 collect-unit-followup.sh ;;
        *) exit 2 ;;
    esac
done
