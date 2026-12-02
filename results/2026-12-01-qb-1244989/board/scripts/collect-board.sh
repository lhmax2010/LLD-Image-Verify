#!/usr/bin/env bash
# Bash 3.2 compatible. All board-side operations read files and system status.
set -o pipefail
export LC_ALL=C SYSTEMD_COLORS=0 SYSTEMD_PAGER=cat

escape() {
    local v=$1
    v=${v//\\/\\\\}
    v=${v//$'\t'/\\t}
    v=${v//$'\r'/\\r}
    v=${v//$'\n'/\\n}
    escaped=$v
}

section() {
    local label=$1 status
    shift
    printf 'SECTION\t%s\n' "$label"
    "$@" 2>&1
    status=$?
    printf 'SECTION_END\t%s\t%s\n' "$label" "$status"
}

aliases() {
    local alias target before after
    for alias in /bin /sbin /lib /lib/modules /lib64 /opt /opt/usr /boot /hal; do
        target=$(readlink -f -- "$alias" 2>/dev/null) || target=
        before=$(stat -Lc '%D:%i' -- "$alias" 2>/dev/null) || before=
        after=$(stat -Lc '%D:%i' -- "$target" 2>/dev/null) || after=
        printf 'ALIAS\t%s\t%s\t%s\t%s\n' "$alias" "$target" "$before" "$after"
        ls -ld -- "$alias" 2>&1
    done
    return 0
}

configs() {
    local k path exists=0
    k=$(uname -r)
    for path in /proc/config.gz "/boot/config-$k" /boot/config-* \
                "/usr/lib/modules/$k/build/.config" "/usr/lib/modules/$k/source/.config"; do
        if [[ $path == '/boot/config-*' ]]; then
            printf 'CONFIG_GLOB_UNMATCHED\t%s\n' "$path"
            continue
        fi
        if [[ -r $path ]]; then
            exists=1
            printf 'CONFIG_READ\t%s\n' "$path"
            if [[ $path == *.gz ]]; then gzip -dc -- "$path"; else cat -- "$path"; fi |
                grep -E '^(CONFIG_(LD_IS_LLD|LLD_VERSION|CC_IS_CLANG|LTO[^=]*)=|# CONFIG_(LD_IS_LLD|LLD_VERSION|CC_IS_CLANG|LTO[^ ]*) is not set)'
        else
            printf 'CONFIG_UNAVAILABLE\t%s\n' "$path"
        fi
    done
    printf 'CONFIG_READABLE_ANY\t%s\n' "$exists"
}

rpm_inventory() {
    rpm -qa --qf '%{NAME}.%{ARCH} %{EPOCH}:%{VERSION}-%{RELEASE}\n' | sort
}

module_paths() {
    local root m rest want files p name hash method
    root="/lib/modules/$(uname -r)"
    files=$(find -L "$root" -type f \( -name '*.ko' -o -name '*.ko.gz' -o -name '*.ko.xz' -o -name '*.ko.zst' \) 2>/dev/null)
    while read -r m rest; do
        [[ -n $m ]] || continue
        p=
        if command -v modinfo >/dev/null 2>&1; then
            p=$(modinfo -n "$m" 2>/dev/null) || p=
        fi
        method=modinfo
        if [[ $p != /* || ! -f $p ]]; then
            want=${m//-/_}
            p=
            method=kernel-module-tree
            while IFS= read -r candidate; do
                [[ -n $candidate ]] || continue
                name=${candidate##*/}
                name=${name%%.ko*}
                [[ ${name//-/_} == "$want" ]] || continue
                if [[ -n $p ]]; then
                    printf 'MODULE_AMBIGUOUS\t%s\t%s\t%s\n' "$m" "$p" "$candidate"
                    p=
                    break
                fi
                p=$candidate
            done <<< "$files"
        fi
        if [[ -n $p ]]; then
            p=$(readlink -f -- "$p")
            hash=$(sha256sum < "$p" 2>/dev/null) || hash=
            printf 'MODULE_FILE\t%s\t%s\t%s\t%s\n' "$m" "$method" "$p" "${hash%% *}"
        else
            printf 'MODULE_MISSING\t%s\n' "$m"
        fi
    done < /proc/modules
}

elf_inventory() {
    local status
    find / \( -path /proc -o -path /sys -o -path /dev -o -path /run \) -prune -o -type f -print0 \
      2> >(while IFS= read -r line; do escape "$line"; printf 'FIND_ERROR\t%s\n' "$escaped"; done) |
    (
        tried=0; seen=0; unreadable=0; failed=0
        while IFS= read -r -d '' path; do
            ((tried+=1))
            if ! { exec 8< "$path"; } 2>/dev/null; then
                ((unreadable+=1))
                escape "$path"
                printf 'UNREADABLE\t%s\n' "$escaped"
                continue
            fi
            magic=
            IFS= read -r -d '' -n 4 magic <&8
            if [[ $magic == $'\177ELF' ]]; then
                escape "$path"
                if sum=$(sha256sum < /proc/self/fd/8 2>/dev/null); then
                    printf 'ELF\t%s\t%s\n' "${sum%% *}" "$escaped"
                    ((seen+=1))
                else
                    printf 'HASH_ERROR\t%s\n' "$escaped"
                    ((failed+=1))
                fi
            fi
            exec 8<&-
        done
        printf 'ELF_COUNTS\t%s\t%s\t%s\t%s\n' "$tried" "$seen" "$unreadable" "$failed"
    )
    status=$?
    wait
    printf 'ELF_FIND_PIPE_STATUS\t%s\n' "$status"
}

device_inode() {
    local stat_line=$1 number major minor
    number=$((16#${stat_line%% *}))
    major=$(( ((number >> 8) & 4095) | ((number >> 32) & 4294963200) ))
    minor=$(( (number & 255) | ((number >> 12) & 4294967040) ))
    printf -v identity '%02x:%02x:%s' "$major" "$minor" "${stat_line#* }"
}

list_processes() {
    local dir pid comm target q result
    printf 'COLLECTOR\t%s\t%s\n' "$$" "$PPID"
    for dir in /proc/[0-9]*; do
        pid=${dir##*/}
        comm=
        IFS= read -r comm < "$dir/comm" 2>/dev/null || comm=
        escape "$comm"
        printf 'PID\t%s\t%s\n' "$pid" "$escaped"
        if target=$(readlink -- "$dir/exe" 2>/dev/null) &&
           q=$(stat -Lc '%D %i' -- "$dir/exe" 2>/dev/null); then
            device_inode "$q"
            escape "$target"
            printf 'EXE\t%s\t%s\t%s\t%s\n' "$pid" "${identity%:*}" "${identity##*:}" "$escaped"
            printf 'EXE_STATUS\t%s\t0\n' "$pid"
        else
            printf 'EXE_STATUS\t%s\t1\n' "$pid"
        fi
        awk -v pid="$pid" '
            function escape(s, i,c,t) {
              for (i=1;i<=length(s);i++) {
                c=substr(s,i,1)
                if (c=="\\") t=t "\\\\"
                else if (c=="\t") t=t "\\t"
                else if (c=="\r") t=t "\\r"
                else t=t c
              }
              return t
            }
            $1 ~ /^[0-9A-Fa-f]+-[0-9A-Fa-f]+$/ && $5 ~ /^[0-9]+$/ && $5 != 0 {
                path=$0
                sub(/^[^ \t]+[ \t]+[^ \t]+[ \t]+[^ \t]+[ \t]+[^ \t]+[ \t]+[^ \t]+[ \t]*/, "", path)
                printf "MAP\t%s\t%s\t%s\t%s\t%s\t%s\n",pid,$1,$2,$4,$5,escape(path)
            }
        ' "$dir/maps" 2>&1
        result=$?
        printf 'MAP_STATUS\t%s\t%s\n' "$pid" "$result"
        awk -v pid="$pid" '
            function emit() {
                if (rx && have_rss && have_pss)
                    printf "MEM\t%s\t%s\t%s\t%s\t%s\t%s\n",pid,range,dev,ino,pss,rss
            }
            $1 ~ /^[0-9A-Fa-f]+-[0-9A-Fa-f]+$/ && $5 ~ /^[0-9]+$/ {
                emit()
                rx=($2=="r-xp" && $5!=0)
                range=$1; dev=$4; ino=$5
                have_rss=0; have_pss=0
            }
            /^Pss:/ {pss=$2;have_pss=1}
            /^Rss:/ {rss=$2;have_rss=1}
            END {emit()}
        ' "$dir/smaps" 2>&1
        result=$?
        printf 'SMAPS_STATUS\t%s\t%s\n' "$pid" "$result"
        if [[ -d $dir ]]; then
            printf 'PID_END\t%s\tpresent\n' "$pid"
        else
            printf 'PID_END\t%s\tvanished\n' "$pid"
        fi
    done
}

decode() {
    local v=$1 ch i
    decoded=
    for ((i=0;i<${#v};i++)); do
        ch=${v:i:1}
        if [[ $ch == \\ && $((i+1)) -lt ${#v} ]]; then
            ((i+=1)); ch=${v:i:1}
            case "$ch" in t) ch=$'\t';; r) ch=$'\r';; n) ch=$'\n';; esac
        fi
        decoded=$decoded$ch
    done
}

try_object() {
    local candidate=$1 expect=$2 q mode magic sum
    q=$(stat -Lc '%D %i %f' -- "$candidate" 2>/dev/null) || return 1
    mode=${q##* }
    device_inode "${q% *}"
    [[ $identity == "$expect" ]] || return 1
    if (( (16#$mode & 61440) != 32768 )); then
        object_kind=non-regular
        object_hash=
        return 0
    fi
    if ! { exec 8< "$candidate"; } 2>/dev/null; then return 1; fi
    if ! q=$(stat -Lc '%D %i %f' -- /proc/self/fd/8 2>/dev/null); then
        exec 8<&-
        return 1
    fi
    mode=${q##* }
    device_inode "${q% *}"
    if [[ $identity != "$expect" ]] || (( (16#$mode & 61440) != 32768 )); then
        exec 8<&-
        return 1
    fi
    magic=
    IFS= read -r -d '' -n 4 magic <&8
    object_kind=non-elf
    object_hash=
    if [[ $magic == $'\177ELF' ]]; then
        if ! sum=$(sha256sum < /proc/self/fd/8 2>/dev/null); then
            exec 8<&-
            return 1
        fi
        object_kind=elf
        object_hash=${sum%% *}
    fi
    exec 8<&-
    return 0
}

runtime() {
    local data dev ino kind pid range path key previous='' done_key=0 candidate
    data=$(list_processes)
    printf '%s\n' "$data"
    while IFS=$'\t' read -r dev ino kind pid range path; do
        key="$dev:$ino"
        if [[ $key != "$previous" ]]; then
            if [[ -n $previous && $done_key == 0 ]]; then
                printf 'OBJECT\t%s\t%s\tunreadable\t\t\n' "${previous%:*}" "${previous##*:}"
            fi
            previous=$key
            done_key=0
        fi
        [[ $done_key == 0 ]] || continue
        if [[ $kind == 0 ]]; then
            candidate="/proc/$pid/exe"
        else
            candidate="/proc/$pid/map_files/$range"
        fi
        if ! try_object "$candidate" "$key"; then
            decode "$path"
            [[ $decoded == /* && $decoded != *' (deleted)' ]] || continue
            # Proc prints newlines as \012. Identity is checked again after opening.
            decoded=${decoded//\\012/$'\n'}
            candidate="/proc/$pid/root$decoded"
            try_object "$candidate" "$key" || continue
        fi
        escape "$candidate"
        printf 'OBJECT\t%s\t%s\t%s\t%s\t%s\n' "$dev" "$ino" "$object_kind" "$object_hash" "$escaped"
        done_key=1
    done < <(printf '%s\n' "$data" | awk -F '\t' '
        BEGIN {OFS=FS}
        $1=="EXE" {print $3,$4,0,$2,"-",$5}
        $1=="MAP" {print $5,$6,1,$2,$3,$7}
        $1=="MEM" {print $4,$5,2,$2,$3,""}
    ' | sort -t $'\t' -k1,1 -k2,2 -k3,3 -u)
    if [[ -n $previous && $done_key == 0 ]]; then
        printf 'OBJECT\t%s\t%s\tunreadable\t\t\n' "${previous%:*}" "${previous##*:}"
    fi
}

smoke() {
    section systemctl-failed systemctl --failed --no-pager
    section systemctl-state-failed systemctl list-units --state=failed --no-pager
    section journal-errors journalctl -b -p err --no-pager
    section journal-keywords journal_keywords
    section dmesg-raw dmesg -r
    section boot-time systemd-analyze
    section boot-blame-20 blame
}

journal_keywords() {
    journalctl -b --no-pager |
        grep -Ei 'symbol lookup error|version `|relocation|cannot open shared object|Unknown symbol|module verification|segfault|SIGSEGV|SIGILL|SIGBUS'
    local statuses=("${PIPESTATUS[@]}")
    printf 'JOURNAL_GREP_STATUS\t%s\t%s\n' "${statuses[0]}" "${statuses[1]}"
    return "${statuses[0]}"
}

blame() {
    # sed reads to EOF so the collector retains systemd-analyze's exit status.
    systemd-analyze blame | sed -n '1,20p'
}

printf 'BOARD_STREAM_BEGIN\t%s\n' "$1"
case "$1" in
    core)
        section boot-id cat /proc/sys/kernel/random/boot_id
        section proc-version cat /proc/version
        section kernel-config configs
        section modules cat /proc/modules
        section module-paths module_paths
        section aliases aliases
        section mounts cat /proc/self/mountinfo
        section rpm rpm_inventory
        ;;
    inventory) elf_inventory ;;
    runtime) runtime ;;
    smoke) smoke ;;
esac
printf 'BOARD_STREAM_END\t%s\n' "$1"
