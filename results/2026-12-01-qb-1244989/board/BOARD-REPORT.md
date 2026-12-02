# Board verification · QB 1244989

**Identity passed.** The Raspberry Pi 4 Model B Rev 1.5 at `192.168.108.13:26101` runs `tizen-unified-toolchain_20261201.085118_tizen-headed-armv7l`. All **3,085 readable ELF paths** match the published headed profile plus its ARMv7l RPi boot companion by canonical path and SHA256. All **10 loaded modules** match the installed files and the published LLD Kbuild evidence. [Board identity](evidence/identity.txt) · [Published reference and commit](reference/publication.json) · [Base 20261127.122133 relationship](reference/build.xml)

## 0 · Connect and verify identity

`sdb connect 192.168.108.13` returned already connected. `sdb devices` listed the target as `rpi4`. Every target command selected serial `192.168.108.13:26101`. The device-tree model and release metadata confirm the board and snapshot. `whoami` and `id` showed `owner (UID 5001)`, `root (UID 0)`, and `owner (UID 5001)` before root, under root, and after root off. The boot ID `f3ecb875-034e-4279-873e-6ea09c3cc2bf` stayed the same through both collection attempts. [SDB device list](evidence/sdb-devices.txt) · [ID before](evidence/before-root-on.txt) · [ID under root](evidence/after-root-on.txt) · [ID restored](evidence/after-root-off.txt)

## 1 · Image identity

**RPM inventory.** All **1,248 board package/architecture entries** match. The 1,250-entry image manifest has two image-only entries, `crossgen2-mic.noarch 0:10.0.10-0` and `patchelf.armv7l 0:0.16.1-1.14`. There were zero version differences and zero board-only entries. The MIC list omits epoch. Exact package, architecture, version-release and VCS from checksum-verified Unified and Base metadata supplied the epoch for all 1,250 entries, including `libbpf.armv7l 2:1.6.2-1.1`. [Sorted RPM query](out/rpm-board-sorted.txt) · [RPM comparison](out/rpm-comparison.csv) · [Epoch receipts](reference/published-epochs.csv)

**ELF inventory.** The root scan examined 12,967 regular paths across all mounted filesystems, including `/opt`, `/hal` and the modules mount. It pruned `/proc`, `/sys`, `/dev` and `/run`. It recorded **zero unreadable regular paths, zero hash errors and zero traversal errors**. The collector verified each directory alias with both `readlink -f` and matching device/inode. The aliases were `/bin → /usr/bin`, `/sbin → /usr/sbin`, `/lib → /usr/lib` and `/lib/modules → /usr/lib/modules`. [Raw ELF scan](evidence/inventory.txt) · [Aliases and mounts](evidence/core.txt) · [Path and SHA256 comparison](out/elf-comparison.csv)

| Reference scope | Board paths | Published instances | Matched | Different SHA256 | Board-only | Image-only |
|---|---:|---:|---:|---:|---:|---:|
| Headed profile | 3,085 | 3,200 | 3,001 | 0 | 84 | 199 |
| Headed plus RPi boot | 3,085 | 3,288 | 3,085 | 0 | 0 | 203 |
| Live partitions including boot paths | 3,085 | 3,089 | 3,085 | 0 | 0 | 4 |

The RPi boot companion accounts for all 84 paths outside the headed-only comparison. The combined 203 image-only instances consist of 199 packaged ramdisk entries and four boot firmware ELFs. The four are `/boot/start4.elf`, `/boot/start4cd.elf`, `/boot/start4db.elf` and `/boot/start4x.elf`. There was no separate `/boot` mount during the scan. The firmware paths are absent from the mounted filesystem view.

## 2 · Kernel and modules

`uname -a` reports Linux `6.12.80-arm-rpi4-v7l` built on Dec 1 at 09:51:31 UTC. `/proc/version` records **Clang 22.1.8 and LLD 22.1.8**. No readable config was found at `/proc/config.gz`, `/boot/config-6.12.80-arm-rpi4-v7l`, any `/boot/config-*`, or the installed modules’ `build/.config` and `source/.config`. This leaves CONFIG_LD_IS_LLD, CONFIG_LLD_VERSION, CONFIG_CC_IS_CLANG and CONFIG_LTO_* unverified from live configuration.

All ten `/proc/modules` entries resolved with `modinfo -n`. Each installed file matched the published RPi boot path and SHA256 and its recorded `LLVM=1` and target-specific `LD [M]` evidence. The table retains the full entry, source RPM and exact log lines. [Module evidence](out/loaded-modules.csv) · [Kernel and config capture](evidence/core.txt)

## 3 · Runtime coverage

The collector enumerated **205 PIDs**. Maps and smaps opened for **203/205**. PIDs 19196 and 19225 vanished during collection. There were no persistent maps permission denials. The capture found 54 PIDs with file-backed maps and 54 readable executable links. It identified 570 distinct ELF objects by device and inode, checking the identity again on the opened descriptor before hashing.

A process/object pair counts once when a process maps that object. Pss and Rss are the KiB sums of the file-backed `r-xp` VMAs from smaps. Pss apportions shared pages and Rss counts those pages for each process mapping them. The capture sampled PIDs sequentially and includes the SDB and collector processes.

| Verdict | Unique ELF objects | Process/object pairs | Executable Pss (KiB) | Executable Rss (KiB) |
|---|---:|---:|---:|---:|
| LLD 22.1.8 | 479 | 2,214 | 8,037 | 24,340 |
| LLD-OTHER | 0 | 0 | 0 | 0 |
| NOT-LLD | 80 | 1,083 | 4,133 | 98,016 |
| UNKNOWN | 4 | 6 | 6 | 20 |
| Prebuilt | 7 | 7 | 4,260 | 4,260 |
| **Total** | **570** | **3,310** | **16,436** | **126,636** |

The expected marker covers **84.04% of unique ELF objects** and **66.89% of process/object pairs**. The 91 outside the expected marker comprise 55 associated with earlier Base toolchain inputs, 25 associated with GCC-selected builds, seven prebuilt objects and four HAL objects with no verified debuginfo. The table gives each path, package, source RPM, cause, and mapping process names and PIDs. [All mapped objects](out/runtime-objects.csv) · [All 91 outside Tizen LLD](out/runtime-outside-lld.csv) · [PID coverage](out/process-coverage.csv)

Five prebuilt files under `/usr/apps/org.tizen.homescreen` have no RPM file owner in the published scan. The board has the `org.tizen.homescreen.armv7l` app RPM installed, and the archived receipts match the five files by SHA256 to nested TPK members from `org.tizen.homescreen-1.0.0-1.src.rpm`. The table records the app association and preserves the unassigned file ownership. [Sorted RPM inventory](out/rpm-board-sorted.txt) · [Source-member receipts](reference/exception-instances.csv)

The remaining 147 mapped identities comprise 134 non-ELF regular files and 13 nonregular mappings. They account for zero executable Pss and Rss in this sample. The first runtime attempt timed out on the mapped DRM device group at `/dev/dri/renderD128`. The retry checked the file type with stat before opening a mapped object and kept nonregular mappings as metadata. The reported runtime tables use the completed retry. [Timeout and retry receipt](evidence/initial-attempt/runtime-timeout.txt)

## 4 · Smoke check

| Check | Result |
|---|---|
| `systemctl --failed` | 0 loaded failed units |
| `systemctl list-units --state=failed` | 0 loaded failed units |
| `journalctl -b -p err --no-pager` | 48 error lines, retained in full |
| dmesg err or above | 1 of 753 priority-tagged records |
| Linker and crash keyword sweep | 0 matches in the boot journal and 0 in dmesg |
| `systemd-analyze` and its first 20 blame lines | Both commands returned 127. The executable is absent from PATH and the installed systemd package listing. |

The kernel error was `<3>[   12.534983] brcmfmac: brcmf_sdio_htclk: HT Avail timeout (1000000): clkctl 0x50`. It records a Wi-Fi hardware clock timeout. The journal errors comprise 45 failed ConnMan Ethernet setup starts, two failed Wi-Fi tethering manager starts and one user-generator exit with status 1. The recorded lines provide no specific evidence of a linker failure. [Full journal errors](out/journal-errors.txt) · [Severity-filtered kernel error](out/dmesg-errors.txt)

Each requested term returned zero hits in both sources. The terms were `symbol lookup error`, “version” followed by a backtick, `relocation`, `cannot open shared object`, `Unknown symbol`, `module verification`, `segfault`, `SIGSEGV`, `SIGILL`, and `SIGBUS`. [Counts by term and source](out/smoke-keyword-counts.csv) · [Matched lines](out/smoke-keywords.csv) · [Full smoke capture](evidence/smoke.txt)

The read-only systemd manager query supplies a fallback baseline. Its monotonic clock records userspace start at **8.906847 s** and boot completion at **48.430191 s**, a userspace interval of **39.523344 s**. Firmware, loader and initrd timestamps and per-unit blame remain unavailable. [Manager timestamp fallback and final owner identity](evidence/boot-manager-fallback.txt)

### Follow-up on the 48 boot journal errors

The follow-up verified the same snapshot and boot ID. The original capture's 48 error lines cover 45 failed starts of the Ethernet setup service, two failed starts of the Wi-Fi tethering service and one exit from the ISU user generator. Times below are seconds since boot. [Original error lines](out/journal-errors.txt) · [Unit definitions, status and monotonic journal](evidence/followup/followup.txt)

| Unit or generator | Command | Failed invocation | State at follow-up |
|---|---|---|---|
| `setup-mac-ip.service` | `/usr/bin/setup-mac-ip.sh`, with `/bin/sh → /usr/bin/bash` | First exit at 48.377223, `code=exited, status=1/FAILURE`, `Result=exit-code`. All 158 completed attempts in the captured unit journal have the same status. | `activating/start`, `ExecMainCode=0`, `ExecMainStatus=0`, `Result=success` while the next attempt was running. `NRestarts=158`, then 162 in a later sample. |
| `wifi-tethering-manager.service` | `/usr/bin/wifi-tethering-manager` | 15.535253 and 16.121692, both `code=exited, status=1/FAILURE`, `Result=exit-code`. | Third attempt acquired the D-Bus name and reached `Started` at 16.745064. It stopped successfully at 27.015827. The current inactive unit reports `ExecMainCode=2`, `ExecMainStatus=15` (SIGTERM from that final invocation), `Result=success`, `NRestarts=2`. |
| `isu-user-generator`, invoked by the manager for `user@5001.service` | `/usr/lib/systemd/user-generators/isu-user-generator → /usr/libexec/isu-generator`, with `/bin/bash` | At 16.378077, PID 678 logged `/usr/lib/systemd/user-generators/isu-user-generator failed with exit status 1.` The record has `_UID=5001`. | This is a systemd generator hook. It has no service unit or separate `ExecMainStatus`, `Result`, or `NRestarts`. The service-name query returned an empty fragment and no `ExecStart`. |

**Ethernet configuration failure.** The journal records `ERROR: connmanctl config failed for ethernet_fe:92:16:81:08:13_cable`. The installed script forms its target by lowercasing the MAC while retaining the colons. The active ConnMan daemon's read-only `GetServices` response identifies the Ethernet object as `/net/connman/service/ethernet_fe9216810813_cable`. That identifier mismatch explains the missing target. The script waits up to 30 seconds for a service containing its colon-delimited MAC, and exits 1 if `connmanctl config` fails. Both the script and its unit are unowned by any installed RPM. The board has an active `eth0` device. [Script, ownership, service-object response and status](evidence/followup/details/followup-details.txt)

**Wi-Fi startup failure.** Systemd retained the two exit statuses. The unit journal and retained DLog entries contain no application error text for those attempts. The same boot's kernel logged two missing BCM43455 firmware files (`error -2` at 11.532071 and 11.532143) and `HT Avail timeout (1000000)` at 12.534983. The live network listing showed no WLAN interface. Those are independent Wi-Fi device initialization failures and support a device-readiness explanation. The manager's exact reason for returning 1 is unconfirmed. The same binary reached D-Bus readiness on attempt three, and the captured logs contain no loader or crash diagnostic for the failed attempts. [Kernel records](evidence/followup/early-kernel-network.txt) · [Unit journal](evidence/followup/followup.txt) · [DLog capture status](evidence/followup/context/followup-context.txt)

**ISU user generator failure.** The journal retains the exit status but no generator stderr. The installed, SHA256-matched Bash script uses `set -e`. With `boot_status: success` it calls `set_boot_status "failed"`, which first tries to create `/opt/isu/.boot_status.tmp`. Root observed `boot_status: success` and a `system:system` directory with mode `0755`. A read-only check confirmed UID 5001 could not write there. This is a concrete permissions failure path consistent with exit 1. The boot journal does not identify the specific shell command that exited. [Generator code](evidence/followup/isu-generator-source.txt) · [Status file metadata](evidence/followup/details/followup-details.txt) · [Journal sender](evidence/followup/context/followup-context.txt) · [Owner access check](evidence/followup/context/generator-owner-access.txt)

**Restart timing and SDB impact.** Systemd's `Restart=on-failure` and `RestartSec=5` drive the attempts. The unit had no triggers and `list-timers --all` listed zero timers. In the follow-up journal, 158 exits were **36.420–37.172 seconds apart** (median **36.578 s**). Systemd scheduled each restart **5.005–5.257 seconds** after exit. For example, the service started at 5814.490930 and the kernel recorded `eth0` link down at 5814.557477 and back up at 5817.855350. The board's established TCP/26101 socket matched the workstation's SDB connection and the return route went through `eth0`. The carrier drop therefore interrupts the network path SDB uses for about three seconds at a time. The capture completed over an established session. It does not measure individual TCP reconnects or packet loss. [All restart timestamps](out/ethernet-restarts.csv) · [Link events](evidence/followup/context/followup-context.txt) · [Board route and established socket](evidence/followup/followup.txt) · [Workstation route and socket](evidence/followup/workstation-route.txt)

| Group | Entry point and key helper verdicts | Unique ELF paths in static dependency evidence |
|---|---|---|
| Ethernet setup | Shell script, Bash `NOT-LLD`. `connmanctl` is LLD 22.1.8. `ip` and `logger` are `NOT-LLD`. Toybox `grep`, `tr`, and `sleep` are `UNKNOWN`. | 10 LLD 22.1.8, 15 `NOT-LLD`, 3 `UNKNOWN` |
| Wi-Fi tethering | `wifi-tethering-manager` is LLD 22.1.8. Its Wi-Fi manager, Wi-Fi Direct, dlog and GLib libraries are LLD 22.1.8. Its loader, glibc and GCC runtime libraries are `NOT-LLD`. | 40 LLD 22.1.8, 25 `NOT-LLD` |
| ISU generator | Shell script, Bash `NOT-LLD`. The class of each possible external helper is listed in the evidence, including LLD 22.1.8 for `dlogsend` and `systemd-escape`. | 4 LLD 22.1.8, 17 `NOT-LLD`, 11 `UNKNOWN` |
| ConnMan daemon used by the setup script | `connmand` is LLD 22.1.8. The daemon remained active and `NRestarts=0`. | 10 LLD 22.1.8, 10 `NOT-LLD` |

The table covers entry points, script interpreters and helper executables, their ELF interpreters, and direct and transitive `DT_NEEDED` libraries. Host `readelf` inspected the extracted headed ARMv7l files. Dependency resolution used the recorded board loader cache and any ELF `RUNPATH`. Each ELF has a board SHA256 and a matching image record. The table also cites `runtime-objects.csv` for matching objects observed in the earlier sample. These are static dependency paths and include possible script branches. Dynamically loaded plug-ins and libraries actually mapped by each short-lived failed invocation were not captured. [Per-file linker verdicts and dependency edges](out/unit-linker-verdicts.csv) · [Analysis summary](evidence/followup/analysis-summary.txt) · [Replay script](scripts/analyze-unit-followup.py)

The follow-up streamed three read-only collections. The evidence records the original boot ID and restored `owner` UID 5001 after each collection. All three helper-directory listings stayed unchanged. [First cleanup](evidence/followup/cleanup-status.txt) · [Detail cleanup](evidence/followup/details/cleanup-status.txt) · [Final cleanup](evidence/followup/context/cleanup-status.txt)

```bash
BOARD_EVIDENCE_SUFFIX=/followup bash scripts/run-board.sh followup
BOARD_EVIDENCE_SUFFIX=/followup/details bash scripts/run-board.sh followup-details
BOARD_EVIDENCE_SUFFIX=/followup/context bash scripts/run-board.sh followup-context
python3 scripts/analyze-unit-followup.py /path/to/extracted/headed-armv7l/rootfs
```

## 5 · Cleanup and comparison with QB 1243921

The scripts streamed over SDB stdin throughout. Both attempts verified that the `/tmp/lld-board.*` listing was identical before and after collection. No board helper directory was created. `sdb root off` succeeded and the final shell confirmed UID 5001 and the original boot ID. [Cleanup status](evidence/cleanup-status.txt) · [First attempt cleanup](evidence/initial-attempt/cleanup-status.txt)

| Same headed ARMv7l profile | QB 1243921 board | QB 1244989 board |
|---|---:|---:|
| Headed packages matched / image-only | 1,248 / 2 | 1,248 / 2 |
| Board ELF paths matched to headed plus RPi boot | 2,954 | 3,085 |
| Image-only instances in headed plus RPi boot | 334 | 203 |
| Regular paths unreadable | 402 | 0 |
| Loaded modules with path, SHA256 and Kbuild proof | 10/10 | 10/10 |
| Failed systemd units | 0 | 0 |
| Kernel errors or above | 1 | 1 |

The previous QB 1243921 board capture used UID 5001, could only classify the collector’s five mapped objects and lacked access to the boot error journal. It also recorded 458 traversal access denials. Runtime ELF and memory distributions are available for the current capture only. [Archived comparison baseline](reference/qb1243921-board-summary.json)

## Commands and replay

The included scripts record the SDB transport and exact collection commands. The first pass used the full mode sequence and timed out in runtime. The successful second pass used `runtime smoke`. Remote collection ran with `nice -n 15 ionice -c 3`. The final analysis can be replayed locally using the included reference data and captures.

```bash
sdb connect 192.168.108.13
sdb devices
sdb -s 192.168.108.13:26101 shell "$(python3 -c 'import pathlib,shlex; print("sh -c "+shlex.quote(pathlib.Path("scripts/identity.sh").read_text()))')"
# Continue only after verifying the snapshot and profile:
bash scripts/run-board.sh
# Successful runtime and smoke retry:
bash scripts/run-board.sh runtime smoke
python3 scripts/analyze-board.py
```

[Identity commands](scripts/identity.sh) · [Root lifecycle and stream commands](scripts/run-board.sh) · [Exact RPM, ELF, module, procfs and smoke commands](scripts/collect-board.sh) · [Local analysis](scripts/analyze-board.py)

The capture performed no flashing, reboot, package changes, configuration changes or application launches. The evidence is ready for local review.
