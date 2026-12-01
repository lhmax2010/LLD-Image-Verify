#!/usr/bin/env bash
# Run through an existing read-only board shell. Read real file trees once.
set -o pipefail
export LC_ALL=C

escape() {
    local value=$1
    value=${value//\\/\\\\}
    value=${value//$'\t'/\\t}
    value=${value//$'\r'/\\r}
    value=${value//$'\n'/\\n}
    escaped=$value
}

printf 'BOARD_ELF_V1\n'
find / \( -path /proc -o -path /sys -o -path /dev \) -prune -o -type f -print0 2> >(while IFS= read -r line; do
    escape "$line"
    printf 'FIND_ERROR\t%s\n' "$escaped"
done) | (
    tried=0
    seen=0
    unreadable=0
    failed=0
    while IFS= read -r -d '' path; do
        ((tried+=1))
        magic=
        if [[ ! -r $path ]]; then
            ((unreadable+=1))
            escape "$path"
            printf 'UNREADABLE\t%s\n' "$escaped"
            continue
        fi
        # A NUL before offset four terminates the read and rules out ELF.
        { IFS= read -r -d '' -n 4 magic < "$path"; } 2>/dev/null
        [[ $magic == $'\177ELF' ]] || continue
        if sum=$(sha256sum < "$path" 2>/dev/null); then
            digest=${sum%% *}
            escape "$path"
            printf 'ELF\t%s\t%s\n' "$digest" "$escaped"
            ((seen+=1))
        else
            ((failed+=1))
            escape "$path"
            printf 'HASH_ERROR\t%s\n' "$escaped"
        fi
    done
    printf 'ELF_COUNTS\t%s\t%s\t%s\t%s\n' "$tried" "$seen" "$unreadable" "$failed"
)
status=$?
wait
printf 'BOARD_ELF_END\t%s\n' "$status"
