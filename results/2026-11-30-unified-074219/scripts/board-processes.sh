#!/usr/bin/env bash
# Collect runtime evidence without changing device state.
export LC_ALL=C

section() {
    local label=$1 status
    shift
    printf 'SECTION\t%s\n' "$label"
    "$@"
    status=$?
    printf 'SECTION_END\t%s\t%s\n' "$label" "$status"
}

escape() {
    local value=$1
    value=${value//\\/\\\\}
    value=${value//$'\t'/\\t}
    value=${value//$'\r'/\\r}
    value=${value//$'\n'/\\n}
    escaped=$value
}

sample() {
    local path=$1 stat_fields magic digest before
    [[ $path == /* && $path != *' (deleted)' ]] || return 0
    escape "$path"
    [[ $sampled != *$'\n'"$escaped"$'\n'* ]] || return 0
    sampled="$sampled$escaped"$'\n'
    digest=-
    if stat_fields=$(stat -Lc '%d %i %s %Y' -- "$path" 2>/dev/null); then
        magic=
        if [[ -r $path && -f $path ]]; then
            { IFS= read -r -d '' -n 4 magic < "$path"; } 2>/dev/null
            if [[ $magic == $'\177ELF' ]]; then
                magic=ELF
                before=$stat_fields
                if digest=$(sha256sum < "$path" 2>/dev/null); then
                    digest=${digest%% *}
                    stat_fields=$(stat -Lc '%d %i %s %Y' -- "$path" 2>/dev/null)
                    [[ $before == "$stat_fields" ]] || digest=-
                    stat_fields=$before
                else
                    digest=-
                fi
            else
                magic=NON_ELF
            fi
        else
            magic=UNREADABLE
        fi
        printf 'STAT\t%s\t%s\t%s\t%s\n' "$magic" "$stat_fields" "$digest" "$escaped"
    else
        printf 'STAT_FAIL\t%s\n' "$escaped"
    fi
}

processes() {
    local dir pid comm exe span flags offset device inode object file_label
    local sampled=$'\n'
    printf 'COLLECTOR\t%s\t%s\n' "$$" "$PPID"
    for dir in /proc/[0-9]*; do
        [[ -d $dir ]] || continue
        pid=${dir##*/}
        comm=
        { IFS= read -r comm < "$dir/comm"; } 2>/dev/null || true
        escape "$comm"
        printf 'PID\t%s\t%s\n' "$pid" "$escaped"
        if exe=$(readlink -- "$dir/exe" 2>/dev/null); then
            escape "$exe"
            printf 'EXE\t%s\t%s\n' "$pid" "$escaped"
            sample "$exe"
        else
            [[ -d $dir ]] && file_label=unavailable || file_label=exited
            printf 'EXE_FAIL\t%s\t%s\n' "$pid" "$file_label"
        fi
        if {
            while IFS=' ' read -r span flags offset device inode object; do
                # Anonymous mappings have no comparable file identity.
                [[ $inode =~ ^[0-9]+$ && $inode != 0 && $object == /* ]] || continue
                escape "$object"
                printf 'MAP\t%s\t%s\t%s\t%s\t%s\t%s\n' "$pid" "$device" "$inode" "$flags" "$offset" "$escaped"
                sample "$object"
            done
        } < "$dir/maps" 2>/dev/null; then
            printf 'MAPS_READ\t%s\n' "$pid"
        else
            [[ -d $dir ]] && file_label=unavailable || file_label=exited
            printf 'MAPS_FAIL\t%s\t%s\n' "$pid" "$file_label"
        fi
    done
}

section processes processes
section boot-id-end cat /proc/sys/kernel/random/boot_id
printf 'BOARD_RUNTIME_END\n'
