# Phase 16A · 监管器验证记录

**主机八个强制场景通过，真实设备预检待批准。** 运行使用本机隔离的进程组、专用目录及模拟程序。每个场景的预期、实际退出、判定、信号、计时、独立组清单和外部对照进程结果见 [测试矩阵](DEVICE_SUPERVISOR_TEST_RESULTS.csv)。

- 正常、非零、普通超时和 runner 返回 0 但输出 `FAIL;TIMEOUT` 按证据正确区分。普通超时发出 TERM 后已经排空，无需 KILL。
- fork 继承场景的 runner 先退出，monitor 等待其后代退出。忽略 TERM 和连接断开场景在设备端逻辑中达到超时后发 TERM，按实测间隔发 KILL，并通过独立 PID/PGID 检查；同 UID 但在其他会话中的对照进程仍存活。断线是主机 observer 的 SIGHUP 模拟。
- 身份不明场景故意错置已记录的启动时钟，实际验证分支拒绝发送信号。模拟 runner 自然退出，结果保持 blocked。一次迭代发现 monitor 与后代同时死亡时可能无该后代单独的 wait 记录。最终判据要求独立的 PID/进程组无残留，且记录内核提供的退出状态。
- 四项模拟 bus 快照检查覆盖正常移除、有残留、缺少创建证据及系统 bus 身份变化。模拟结果验证判定逻辑；真实 kdbusfs 清理待实机检验。独立 `ps` 校验器另外检查了空组、有活动进程和截断快照这三种输入。
- 生产配置以 ARMv7-A / EABI5 soft-float 静态 ELF 构建，未启用主机故障注入。QEMU user-mode 主机自检结果为 `TIMEOUT 1`，启动至 TERM 为 20,000 ms，TERM 至 KILL 为 1,900 ms，watchdog 记录 `ECHILD`。初次 QEMU 探测不支持 `close_range`，最终候选在 `ENOSYS` 时通过 `/proc/self/fd` 关闭继承 FD，并完成这项自检。该结果属于主机模拟。

ARM 候选 ELF 的 SHA-256 为 `d6895150d9fcab253a4156b5cf0d0ad0698dc7c26a7d9d8c8c75289c89bb9265`。Phase 16 对目标设备未发起 SDB 操作。 [复验](REPRODUCE.md) · [设备审批](DEVICE_SUPERVISOR_APPROVAL_REQUIREMENTS.md)
