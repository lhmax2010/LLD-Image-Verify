#!/usr/bin/env bash
set -u
export LC_ALL=C SYSTEMD_COLORS=0 SYSTEMD_PAGER=cat
mode=$1
printf 'BOARD_STREAM_BEGIN\t%s\n' "$mode"

capture() {
    local section=$1 status
    shift
    printf 'SECTION\t%s\n' "$section"
    "$@" 2>&1
    status=$?
    printf 'SECTION_END\t%s\t%s\n' "$section" "$status"
}

if [ "$mode" = followup-details ]; then
    capture setup-script nl -ba /usr/bin/setup-mac-ip.sh
    capture file-hashes sha256sum /usr/bin/setup-mac-ip.sh /usr/bin/bash /usr/bin/connmanctl /usr/bin/connmand /usr/bin/wifi-tethering-manager /usr/libexec/isu-generator
    capture setup-ownership rpm -qf /usr/bin/setup-mac-ip.sh /usr/lib/systemd/system/setup-mac-ip.service
    capture setup-failure-state systemctl show -p ExecMainCode,ExecMainStatus,Result,NRestarts,ActiveState,SubState setup-mac-ip.service
    capture connman-service-objects bash -o pipefail -c 'busctl --system --auto-start=no call net.connman / net.connman.Manager GetServices | grep -oE "/net/connman/service/ethernet_[A-Za-z0-9_:]+"'
    capture kernel-net-journal sh -c 'journalctl -k -b -o short-monotonic --no-pager | grep -Ei "eth0|brcmf|wlan0" | tail -90'
    capture dlog-diagnostics sh -c 'timeout 10 dlogutil -d -v threadtime -s WIFI_TETHERING_MANAGER:V ISUGENERATOR:V 2>&1 | grep -Ei "initializ|permission|denied|fail|error|device|ISUGENERATOR|logcat" | grep -viE "passphrase|password|secret|token" | head -90'
    capture generator-manager-journal journalctl -b -o short-monotonic --no-pager _PID=678
    capture generator-config sh -c 'stat -c "%a %U:%G %n" /opt/isu /opt/isu/.boot_status; grep "^boot_status:" /opt/isu/.boot_status'
    capture loader-cache /usr/sbin/ldconfig -p
    capture boot-id cat /proc/sys/kernel/random/boot_id
    printf 'BOARD_STREAM_END\t%s\n' "$mode"
    exit 0
fi

if [ "$mode" = followup-context ]; then
    capture generator-journal-fields sh -c 'journalctl -b --no-pager -o export _PID=678 | grep -E "^(MESSAGE=|_UID=|_GID=|_SYSTEMD_UNIT=|_SYSTEMD_USER_UNIT=|_EXE=|__MONOTONIC_TIMESTAMP=)"'
    capture kernel-link-sample sh -c 'dmesg -r | grep -Ei "eth0.*Link is (Down|Up)|brcmfmac.*(firmware|timeout)" | tail -30'
    capture dlog-context bash -c 'timeout 10 dlogutil -d -v kerneltime -s WIFI_TETHERING_MANAGER:V ISUGENERATOR:V 2>&1 | grep -viE "passphrase|password|secret|token" | head -100; printf "dlogutil/grep/head exit codes: %s\n" "${PIPESTATUS[*]}"'
    capture boot-id cat /proc/sys/kernel/random/boot_id
    printf 'BOARD_STREAM_END\t%s\n' "$mode"
    exit 0
fi

properties=ExecStart,ExecMainCode,ExecMainStatus,Result,NRestarts,Restart,RestartUSec,TimeoutStartUSec,ActiveState,SubState,MainPID,FragmentPath,SourcePath,Triggers,TriggeredBy
for unit in setup-mac-ip.service wifi-tethering-manager.service connman.service; do
    capture "$unit-show" systemctl show --no-pager -p "$properties" "$unit"
    capture "$unit-definition" systemctl cat --no-pager "$unit"
    if [ "$unit" = connman.service ]; then
        capture "$unit-relevant-journal" sh -c 'journalctl -b -u connman.service -o short-monotonic --no-pager | grep -Ei "eth0|wlan|carrier|connected|tether|static|profile" | tail -100'
    else
        capture "$unit-journal" journalctl -b -u "$unit" -o short-monotonic --no-pager
    fi
done
capture timers systemctl list-timers --all --no-pager
capture generator-unit-query systemctl show --no-pager -p "$properties" isu-user-generator.service
capture generator-journal sh -c 'journalctl -b -o short-monotonic --no-pager _COMM=systemd | grep -E "isu-user-generator|systemd\[678\]"'
capture generator-process-journal journalctl -b -o short-monotonic --no-pager /usr/lib/systemd/user-generators/isu-user-generator
capture generator-file sh -c 'ls -l /usr/lib/systemd/user-generators/isu-user-generator; rpm -qf /usr/lib/systemd/user-generators/isu-user-generator'
capture wifi-relevant-journal sh -c 'journalctl -b -o short-monotonic --no-pager | grep -Ei "wifi-tethering|wifitether|brcmf|wlan0|isu-user-generator|isu_get" | tail -160'
capture link-state sh -c 'for tool in /usr/sbin/ip /sbin/ip /usr/bin/ip /bin/ip; do [ -x "$tool" ] || continue; "$tool" -o -4 addr show; "$tool" -4 route get 192.168.107.11; "$tool" -o link show; break; done; cat /proc/net/route; cat /proc/net/wireless; for d in /sys/class/net/*; do printf "%s " "${d##*/}"; cat "$d/operstate"; done'
capture sdb-tcp awk 'FNR==1 || ($2 ~ /:65F5$/ && $4=="01")' /proc/net/tcp /proc/net/tcp6
capture board-uptime cat /proc/uptime
capture boot-id cat /proc/sys/kernel/random/boot_id
printf 'BOARD_STREAM_END\t%s\n' "$mode"
