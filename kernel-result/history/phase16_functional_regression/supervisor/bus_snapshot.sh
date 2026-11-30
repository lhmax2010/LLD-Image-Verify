#!/bin/sh
# Read-only snapshot. For device use, stream via the approved SDB shell after admission.
set -eu
root=${1:-/sys/fs/kdbus}
owner=$(id -u)
[ -d "$root" ] && [ ! -L "$root" ]
printf 'UID\t%s\n' "$owner"
root_identity=$(stat -c '%d:%i:%f' -- "$root") || exit 2
printf 'ROOT\t%s\n' "$root_identity"
for item in "$root/0-system" "$root/"*-user; do
    [ -d "$item" ] && [ ! -L "$item" ] || continue
    node=$(stat -c '%d:%i:%f' -- "$item") || exit 2
    endpoint=$(stat -c '%d:%i:%f' -- "$item/bus") || exit 2
    [ ! -L "$item/bus" ] || exit 2
    printf 'BUS\t%s\t%s\t%s\n' "${item##*/}" "$node" "$endpoint"
done
for item in "$root/$owner-test-bus-"*; do
    [ -e "$item" ] || [ -L "$item" ] || continue
    node=$(stat -c '%d:%i:%f' -- "$item") || exit 2
    printf 'TEMP\t%s\t%s\n' "${item##*/}" "$node"
done
printf 'END\n'
