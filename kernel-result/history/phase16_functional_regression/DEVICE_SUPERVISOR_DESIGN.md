# Phase 16A · 设备端监管器设计

监管器将单项测试放入独立 Linux 会话和进程组，在设备内使用 `CLOCK_BOOTTIME` 执行 20 秒截止。到期先发送 TERM；若进程组仍未排空，目标间隔为 1,900 ms，给 2,000 ms 上限留出调度余量。设备负载可能影响信号投递，事件日志保留实际间隔。应用必须使用非 root 测试账号。所有设备命令仍待审批。

## 进程与身份

1. 启动器要求独占、当前账号拥有的 `0700` 用例目录。`events.log`、`stdout.log`、`stderr.log` 以 `O_EXCL` 创建。启动器关闭继承的非标准 FD，watchdog 重定向标准流并进入独立会话。启动回执只说明 workload 已获放行，设备结论以原子写入的 `completion` 和日志为准。
2. watchdog 与其 monitor 都设置 Linux child subreaper。monitor 建立另一独立会话和进程组，创建带启动栅栏的 runner。watchdog 先从 `/proc/PID/stat` 校验双方的 PID、父进程、PGID、SID、启动时钟及 UID，再允许 runner 执行。runner 清理继承环境，并以精确参数运行五项允许的单个用例。
3. watchdog 在整个信号阶段保留可等待的 monitor 子进程，观察其状态时用 `WNOWAIT`。每次向进程组发信号前重新校验 monitor 的启动时钟、父进程、UID、PGID 和 SID；这个直接子进程在最终信号前未被回收，PID 无法在校验后被复用成其他进程组。校验失败或发送失败时停止发信号，记录 `IDENTITY_OR_SIGNAL_BLOCKED`，保留现场并停止后续用例。设备权限失败应按 `BLOCKED_ENVIRONMENT` 处理。
4. 正常完成由 monitor 等至 `ECHILD`。发出最后一次信号或收到正常完成后，watchdog 另行等待并尽可能回收收养的子进程，并以自己的 `ECHILD` 写入 `WATCHDOG_DRAINED`。完成后还要独立查询设备进程表，核对记录的 PGID/SID 无成员；实际用例必须同时通过这两类检查。并发死亡时个别后代可能没有单独的 wait 回执，保留已取得的退出状态，按进程组和排空证据判断是否残留。
5. watchdog 自己的进程组与用例隔离，设备文件接收输出，SDB 丢失时不会依赖主机侧计时。重连后按原目录取回证据，回执不明确时禁止启动同一用例的第二份实例。主机模拟覆盖了 observer 收到 SIGHUP 后 watchdog 继续；设备传输链路是否存在额外清理策略仍需实机预检。

## 已审核测试路径

源提交 `1c26a4781d7813abd9ab2fb4c3fad35c52ec8fc8` 的 `kdbus-test.c` `test_run_forked` 会 fork 用例、另 fork 10 秒定时器，并可杀死该对中的测试子进程。`sync-reply` 的 `test-sync.c` 使用线程、fork、`waitpid`、eventfd、向自建子进程发测试信号，以及可能无限等待的请求。`hello`、`message-basic`、`name-basics`、`byebye` 的对应实现为普通进程内调用，本轮的五项精确命令及其调用路径未发现 `setsid`、`setpgid`、`setpgrp`、daemonize、重新执行其他程序或切换 namespace。runner 自带 namespace 路径可调用 `clone`，但五条命令不启用相应选项。本监管依赖该同源、固定摘要、已审查的测试程序保留组身份。不要将其用于可能主动脱离进程组的程序。 [已审核用例与 UAPI](../phase15_functional_test/KDBUS_FUNCTIONAL_TEST_FEASIBILITY.md)

## Bus 与结果核对

每项测试用 `KDBUS_MAKE_ACCESS_WORLD` 在已挂载的 kdbusfs 上创建单独的 `<uid>-test-bus-…`。`test_unprepare_env` 关闭测试的 control FD；内核 `kdbus_handle_release` 的 bus-owner 分支撤销 bus 节点。前后只读快照对照挂载、现有 `0-system` 和 `*-user` 的目录与 endpoint 身份，提取 stderr 的唯一 `Creating bus with name` 日志，再确认对应节点不在后置快照，也没有新增临时节点。源测试的 `CASE;PASS`、真实进程退出值、设备端超时、独立进程表、bus 快照和测试窗口日志均需合格。`CASE;FAIL;TIMEOUT` 即使伴随退出值 0 也列为失败。 [结果脚本](supervisor/verify_case.py) · [快照命令](supervisor/bus_snapshot.sh)

主机验证使用模拟 runner 和模拟文件系统。目标 ARMv7l 监管器仅在主机上构建并通过 QEMU user-mode 自检；目标机运行策略、实际断线行为、真实 kdbusfs 对象释放均等设备批准后检验。 [监管验证](DEVICE_SUPERVISOR_VERIFICATION.md)
