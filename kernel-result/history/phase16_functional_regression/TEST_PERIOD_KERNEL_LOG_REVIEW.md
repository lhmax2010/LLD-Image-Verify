# Phase 16 · 测试期间内核日志

`KERNEL_LOG_REGRESSION = NOT_ASSESSED_NO_DEVICE_TEST_WINDOW`。Phase 16 未建立设备测试时间窗，未采集或分析本轮设备内核日志。Phase 15 的 `dmesg` 可读性检查和 Phase 14 的启动证据保留在各自归档。 [Phase 14 运行报告](../phase14_product_runtime_acceptance/PHASE14_RUNTIME_REGRESSION_REPORT.md)

获批执行时，保存 baseline、每项结束及最终 `dmesg`，记录读取权限、返回状态、UTC 及单调时钟、`boot_id` 和 `uptime`。日志有重叠尾部且 boot ID 一致时，提取测试窗口内新增行，核对 Oops、WARN、Panic、Call Trace、Lockup、kdbus 错误、符号/模块错误及安全策略拒绝。若日志首尾无法重建、环形缓冲丢失、时间源无法关联、出现重启或读取被拒，记录准确的可读区间和缺口。不得用空的可读结果代替完整测试窗口。 [采集命令](REPRODUCE.md)
