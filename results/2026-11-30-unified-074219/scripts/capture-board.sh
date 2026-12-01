#!/usr/bin/env bash
# Collect with the existing SDB credentials. Remote commands read files only.
set -eu
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
out="$root/board"
serial=${1:-192.168.108.25:26101}
mkdir -p "$out"

capture_script() {
    local seconds=$1 script=$2 destination=$3 remote
    remote=$(python3 -c 'import shlex,sys; print("LC_ALL=C nice -n 15 /usr/bin/bash -c " + shlex.quote(open(sys.argv[1]).read()))' "$script")
    if timeout -k 3 "$seconds" sdb -s "$serial" shell "$remote" > "$destination" 2>&1; then
        printf '0\n' > "$destination.status"
    else
        printf '%s\n' "$?" > "$destination.status"
    fi
}

capture_processes() {
    local payload
    payload=$(python3 -c 'import base64,gzip,sys; print(base64.b64encode(gzip.compress(open(sys.argv[1], "rb").read(),mtime=0)).decode())' "$root/scripts/board-processes.sh")
    if timeout -k 3 120 sdb -s "$serial" shell "LC_ALL=C nice -n 15 /usr/bin/bash -c \"\$(printf %s '$payload' | base64 -d | gzip -dc)\"" > "$out/runtime-processes.txt" 2>&1; then
        printf '0\n' > "$out/runtime-processes.txt.status"
    else
        printf '%s\n' "$?" > "$out/runtime-processes.txt.status"
    fi
}

case ${2:-} in
    identity)
        timeout -k 3 40 sdb -s "$serial" shell 'for f in /etc/tizen-release /etc/info.ini /etc/os-release /etc/image-info /etc/tizen-build-id /etc/fstab /proc/cmdline /proc/self/mountinfo; do printf "\n=== %s ===\n" "$f"; if [ -r "$f" ]; then cat "$f"; else echo unavailable; fi; done; printf "\n=== uname ===\n"; uname -a; printf "\n=== /proc/version ===\n"; cat /proc/version; printf "\n=== identity ===\n"; id; printf "\n=== rpm ===\n"; command -v rpm' > "$out/identity.txt" 2>&1
        timeout -k 3 60 sdb -s "$serial" shell 'LC_ALL=C nice -n 15 rpm -qa --qf "%{NAME}\t%{EPOCH}\t%{VERSION}\t%{RELEASE}\t%{ARCH}\t%{SOURCERPM}\n" | LC_ALL=C sort' > "$out/rpm.tsv" 2> "$out/rpm.stderr"
        ;;
    elf) capture_script 600 "$root/scripts/board-elf.sh" "$out/elf-scan.tsv" ;;
    access)
        timeout -k 3 45 sdb -s "$serial" shell 'LC_ALL=C nice -n 15 find / \( -path /proc -o -path /sys -o -path /dev \) -prune -o -type f -print >/dev/null; printf "FIND_STATUS=%s\n" "$?"' > "$out/find-access.txt" 2>&1
        ;;
    runtime)
        capture_script 90 "$root/scripts/board-runtime.sh" "$out/runtime-core.txt"
        capture_processes
        cat "$out/runtime-core.txt" "$out/runtime-processes.txt" > "$out/runtime.txt"
        ;;
    *) printf 'Usage: %s SERIAL {identity|elf|access|runtime}\n' "$0" >&2; exit 2 ;;
esac
