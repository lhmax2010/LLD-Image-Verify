# Phase 16 · 复验与获批后的执行入口

## 当前可运行的主机复验

以下命令在 Phase 16 目录执行，仅使用模拟 runner 和本地文件。需要非 root Linux、`cc`、Python 3，以及 `/proc`。每次为证据选择一个新的目录。一次主机运行约 22 秒，八个模拟场景会在相互隔离的会话中并行运行。

```bash
mkdir -p work
cc -std=c11 -O2 -Wall -Wextra -Werror -DPHASE16_HOST_FIXTURES \
  -o work/supervisor-fixtures supervisor/supervisor.c
cc -std=c11 -O2 -Wall -Wextra -Werror \
  -o work/host-fixture supervisor/host_fixture.c
python3 -B supervisor/host_tests.py work/supervisor-fixtures work/host-fixture \
  work/host-replay-01 work/host-replay-01.csv
```

原始主机日志与初次失败记录保存在本地 `evidence/`。公开 CSV 是正式运行的场景摘要。复核 Phase 15 的 RPM、ELF、UAPI 和历史设备绑定，可从本地运行 `python3 -B ../phase15_functional_test/scripts/verify_test_binding.py`。它只读取主机上已有证据。 [Phase 15 发行物](../phase15_functional_test/KDBUS_FUNCTIONAL_TEST_FEASIBILITY.md)

ARM 候选使用 [交叉工具链与摘要记录](SUPERVISOR_BUILD_PROVENANCE.json) 所列 Ubuntu armel 交叉工具链，仅解包到主机工作目录。若需要重建，将对应包提取到 `$ARM_SYSROOT` 后执行如下命令。构建目标仅是监管器。

```bash
export PATH="$ARM_SYSROOT/usr/bin:$PATH"
export LD_LIBRARY_PATH="$ARM_SYSROOT/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
arm-linux-gnueabi-gcc-13 --sysroot="$ARM_SYSROOT" -static -march=armv7-a \
  -mfloat-abi=soft -std=c11 -O2 -Wall -Wextra -Werror \
  -o work/kdbus-supervisor.armv7l supervisor/supervisor.c
sha256sum work/kdbus-supervisor.armv7l
readelf -h -l -d -A work/kdbus-supervisor.armv7l
```

本地如有 `qemu-arm-static`，可创建新的 `0700` 目录后执行 `qemu-arm-static work/kdbus-supervisor.armv7l --self-check "$HOST_PREFLIGHT_DIR"`，等候该目录的 `completion` 和日志。预期自检超时并排空。归档已完成的是 Linux 主机和 QEMU 模拟，设备自检使用同一 ELF，单独判定。

从 Phase 15 已核验 RPM 提取同一测试 ELF，以下命令只写主机 `work/`。执行前设置 `PHASE15_RPM` 为已归档的发布 RPM。

```bash
set -euo pipefail
printf '%s  %s\n' 1c607b3d98d1cdfd811612d8ea634ec9deed32259c01570a1011b0973db28882 "$PHASE15_RPM" | sha256sum -c -
rpm2cpio "$PHASE15_RPM" | cpio -i --quiet --to-stdout \
  './usr/libexec/linux-tizen-modules-source/tests/kdbus-test' > work/kdbus-test
printf '%s  %s\n' c9df48f29c59562b3bc6b755c5ed89d90ab879334e0c032eeb6ed5fd6ea751fe work/kdbus-test | sha256sum -c -
```

## 以下步骤在获得明确设备授权后执行

以下命令是审批方案的一部分。本轮未触发。`SERIAL` 必须取自获批内部 SDB 记录；若身份不符立即停止。先复核 Phase 15 设备条件和 Phase 16 要求的 kernel/module 标识，记录命令及结果。另采集同一启动的 `boot_id`、`uptime`、`dmesg`、`id` 与 kdbusfs 基线。现有 Linux 内核和 kdbus GNU Build ID 及模块 SHA-256 以 Phase 15 已复核值为期望。 [准入预期](../phase15_functional_test/KDBUS_FUNCTIONAL_TEST_FEASIBILITY.md)

```bash
# 准入及每项前后采集，日志留在主机私有证据目录
sdb -s "$SERIAL" shell 'cat /proc/sys/kernel/random/boot_id /proc/uptime; id; grep "^CapEff:" /proc/self/status; dmesg'
sdb -s "$SERIAL" shell "$(cat supervisor/bus_snapshot.sh)"

# 使用前述已核验的本地 ELF
sdb -s "$SERIAL" shell 'umask 077; mktemp -d /var/tmp/kdbus-phase16.XXXXXX'
# 将唯一且经核对的返回路径设为 STAGE，再进行传输
sdb -s "$SERIAL" push work/kdbus-supervisor.armv7l "$STAGE/kdbus-supervisor"
sdb -s "$SERIAL" push work/kdbus-test "$STAGE/kdbus-test"
sdb -s "$SERIAL" shell "chmod 0700 '$STAGE/kdbus-supervisor' '$STAGE/kdbus-test' && sha256sum '$STAGE/kdbus-supervisor' '$STAGE/kdbus-test'"
```

将两项设备端摘要与[审批文件](DEVICE_SUPERVISOR_APPROVAL_REQUIREMENTS.md)逐项核对。确认 `STAGE` 符合批准目录和安全字符约束，所用工具、权限及 SDB 读证方式均正常。以相同账号检查设备端 `ps -eo pid,pgid,sid` 表头，核对 kdbusfs 快照和 `dmesg` 可读性。在继续前收集设备自检实际回执。

```bash
sdb -s "$SERIAL" shell "mkdir -m 0700 '$STAGE/preflight' && '$STAGE/kdbus-supervisor' --self-check '$STAGE/preflight'"
# 等待设备 completion，分别取回 completion、events.log、stdout.log、stderr.log
sdb -s "$SERIAL" shell 'ps -eo pid,pgid,sid && printf "END\n"'
```

预检应有真实启动到 TERM、TERM 到 KILL 的记录和空 PGID/SID，确认 SDB 恢复后可读到原运行目录。如批准断线模拟，以独立的预检目录重复，关闭本次主机客户端连接后重新取得同一次设备结果；批准另一预检目录及其清理范围。`TIMEOUT 1` 在合成自检中是预期；实际五项用例中是停止条件。SDB 启动命令若返回不明，先逐一只读查询 `completion` 和本项进程组，禁止重复启动。

设备预检通过后，每次仅用一个 `CASE`，依次取 `hello`、`message-basic`、`sync-reply`、`name-basics`、`byebye`。保存每项前后 bus 和内核日志、`ps` 结果与四份设备用例文件。每项判定通过后才能启动下一项。

```bash
sdb -s "$SERIAL" shell "mkdir -m 0700 '$STAGE/$CASE' && '$STAGE/kdbus-supervisor' '$STAGE/$CASE' '$STAGE/kdbus-test' '$CASE'"
sdb -s "$SERIAL" shell 'ps -eo pid,pgid,sid && printf "END\n"' > case-processes.out
python3 -B supervisor/verify_case.py "$LOCAL_CASE_EVIDENCE" "$CASE" \
  case-bus-before.out case-bus-after.out case-processes.out
```

`verify_case.py` 复核设备回执、独立进程快照和 bus 身份。它的通过仍需人工确认同一次启动下的日志窗口，无相关新增内核异常。开始与结束时间、运行耗时和设备侧进程状态来自 `events.log`；内核日志用 `boot_id` 和单调时间关联。所有文件取回、确认无残留并完成复核后，逐一删除本次两个 ELF 和每个用例已知文件 `completion`、`events.log`、`stdout.log`、`stderr.log`，再用 `rmdir` 移除对应目录和 `$STAGE`。遇到部分文件、身份不明或额外残留，保留现场请 Owner 处理。任何用例失败、超时或权限问题都按审批流程中止。 [完整判据](PHASE16_KDBUS_FUNCTIONAL_REPORT.md)
