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

configs() {
    local k
    k=$(uname -r)
    for path in /proc/config.gz "/boot/config-$k" "/usr/lib/modules/$k/build/.config" "/usr/lib/modules/$k/source/.config"; do
        printf 'CONFIG_PATH\t%s\n' "$path"
        if [[ -r $path ]]; then
            if [[ $path == *.gz ]]; then zcat "$path"; else cat "$path"; fi |
                grep -E '^(CONFIG_(LD_IS_LLD|LLD_VERSION|CC_IS_CLANG|LTO[^=]*)=|# CONFIG_(LD_IS_LLD|LLD_VERSION|CC_IS_CLANG|LTO[^ ]*) is not set)'
        else
            ls -ld "$path" 2>&1
        fi
    done
    return 0
}

paths() {
    local path target
    for path in / /opt /opt/usr /bin /sbin /usr/bin /usr/sbin /lib /usr/lib /lib64 /usr/lib64 /lib/modules /usr/lib/modules /boot /hal; do
        target=$(readlink -f -- "$path" 2>/dev/null) || target=
        printf 'PATH\t%s\t%s\n' "$path" "$target"
        ls -ld "$path" 2>&1
    done
}

kernel_log() {
    dmesg -r
}

section boot-id-start cat /proc/sys/kernel/random/boot_id
section proc-version cat /proc/version
section kernel-config configs
section modules cat /proc/modules
section mounts paths
section failed-units systemctl --failed --all --no-pager --no-legend --plain
section journal-errors journalctl -b -p err --no-pager -o short-precise
section kernel-log kernel_log
