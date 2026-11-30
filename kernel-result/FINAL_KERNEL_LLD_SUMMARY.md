# Kernel LLD 最终结项摘要

**工程验收完成，LLD-KERNEL-001 为 `CLOSED_ENGINEERING`。PM 批准结束 Side-effect 优化专项。** LLVM 22.1.8 保留 Clang 与 LLD 共享的 `libLLVM.so.22.1`、默认动态重定位格式和现有 Debug String Merging 实现。Phase 16 设备功能执行暂缓，产品合入准备保持 `PENDING`。 [PM 工程决定](history/phase14_product_runtime_acceptance/PM_PHASE13_FINAL_DECISION.md) · [候选方案决策矩阵](OPTIMIZATION_DECISION_MATRIX.csv) · [最新产品门槛](history/phase16_functional_regression/PRODUCT_MERGE_UPDATED_GATE_MATRIX.csv)

## Kernel 适配与受控因果

- **目标**为 Raspberry Pi 4 ARMv7l 非 RT，内核 `6.12.80-arm-rpi4-v7l`。历史核查覆盖主内核、ARM 解压器和 59 个模块。旧 QB `20261120.082536` 的主内核、解压器及 52 个树内和 7 个树外模块最终链接获工程 E3，`vmlinux.o` 获具名 E3。旧 QB 的 `kdbus.o` 中间链接保留 `BFD_PATH_POSSIBLE`。 [初始技术报告](history/kernel_lld_verification_20261120/KERNEL_LLD_VERIFICATION_REPORT.md) · [Phase 9 工程验收及例外](history/kernel_lld_verification_20261120/pm_review_round3/KERNEL_LLD_ENGINEERING_ACCEPTANCE.md)
- **修复**在 `platform/kernel/linux-tizen-modules-source` 的 `kernel/Makefile` 删除一行 `LD = ${CROSS_COMPILE}ld`。Kbuild 继续为 LLVM 或 GCC 路径提供有效 `LD`。模块最终链接的独立规则继续继承它。提交 `1c26a4781d7813abd9ab2fb4c3fad35c52ec8fc8` 经独立远程取回验证，已进入新 QB `20261125.130358`。新 QB 的 `kdbus.o` 中间和 `kdbus.ko` 最终链接均判为 LLVM LLD 22.1.8、E3。工程验收为 PASS，严格验收仍为 `CONDITIONAL_PASS`。 [覆盖根因](history/kernel_lld_verification_20261120/pm_review_round3/KDBUS_LD_OVERRIDE_ROOT_CAUSE.md) · [Gerrit Sandbox 提交](history/phase10_kdbus_sandbox/KDBUS_LD_FIX_SUBMISSION_REPORT.md) · [Phase 11 PM 验收](history/phase11_pm_final_acceptance/PM_PHASE11_FINAL_ACCEPTANCE.md)
- **因果**由 Phase 12 同源受控 A/B 确认。唯一源码差异是上述一行，19 个有序对象和响应文件的摘要一致。四个成功的 `execve` 关联工具摘要、完整命令及产物。修复前 BFD 2.43 生成中间对象，修复后 LLD 22.1.8 生成，两组最终链接均为 LLD。冻结重放使用共同的最终元数据、BTF 和 strip 流程。E4 对应这些受控作业。已发布的历史 E3 和旧路径评级按原证据保持。 [A/B 执行证据](history/phase12_controlled_benchmark/evidence/build/controlled-builds.json) · [冻结重放](history/phase12_controlled_benchmark/evidence/replay/link-replay.json)
- **兼容性**为 `STATIC_ABI_COMPATIBILITY = PASS`、`GCC_COMPATIBILITY = PASS_RPI4_ARMV7L_NON_RT`。Phase 11 的 59/59 ELF、46 次 Makefile 对比和 2,972 条 kdbus 重定位核对通过。新旧 QB 各 356 个树外模块导入 CRC 匹配对应 SDK，其他六个树外模块逐字节一致。Phase 12 的三组真实 GCC/BFD A/B 各有七个安装形式模块逐字节一致，覆盖本板型的三种已测工具链路径。 [Phase 11 数量与证据](history/phase11_pm_final_acceptance/PM_PHASE11_FINAL_ACCEPTANCE.md) · [真实 GCC/BFD 兼容性](history/phase12_controlled_benchmark/GCC_COMPATIBILITY_REPORT.md)

## 尺寸与代价

| 固定输入 A/B 指标 | BFD | LLD | 改变 |
| --- | ---: | ---: | ---: |
| `kdbus.o` | 2,505,192 Bytes | 1,998,564 Bytes | −506,628 Bytes（20.22%） |
| 其中 `.debug_str` | 601,961 Bytes | 95,814 Bytes | −506,147 Bytes（占对象净减少量约 99.91%） |
| 已剥离 `kdbus.ko` | 162,584 Bytes | 161,292 Bytes | −1,292 Bytes（0.79%） |
| 默认链接墙钟中位数 | 5.647 ms | 11.878 ms | +6.231 ms（+110.33%） |
| 默认链接进程 Peak RSS 中位数 | 7,700 KiB | 53,348 KiB | +45,648 KiB（+592.83%） |

最终 `.symtab` 减少 1,296 Bytes（9.24%），对应少 81 个冗余 ARM `$d` 数据映射符号。`.ARM.attributes` 增加 4 Bytes，`.text`、`.rodata`、`.data`、`.bss` 大小保持一致。已检查的有效区域边界、代码、重定位和静态 ABI 保持兼容。独立发布版本间存在其他构建差异，补丁归因以冻结 A/B 为准。Phase 12 的 160 条原始样本和置信区间已复算。PM 接受此 kdbus 场景的构建代价。设备运行内存、运行性能、压缩包体积变化及整包构建吞吐没有量测结论。 [逐节归因](history/phase13_final_acceptance/INTERMEDIATE_SIZE_ATTRIBUTION.csv) · [最终收益记录](history/phase14_product_runtime_acceptance/FINAL_LLD_BENEFIT_SUMMARY.md) · [正式性能基线](history/phase12_controlled_benchmark/LINKER_BENCHMARK_SUMMARY.csv)

## Side-effect 最终决定

- 受控诊断分别证实了大型 LLVM 共享依赖的启动与 RSS 成本，以及 `.debug_str` 拆分、去重和后续重定位路径的耗时。单线程处理固定小型 `-r` 在同轮八核约束下改善 13.82%，仍高于 BFD 的耗时和 RSS。线程内部代价尚未拆分。 [根因摘要](SIDE_EFFECT_ROOT_CAUSE_SUMMARY.md)
- 组件静态链接和专用 DSO 都能缩短固定链接耗时，同时提高单进程 Peak RSS、Clang/LLD 混合 PSS 和安装体积。RELR 可减小元数据与 PSS，同时拖慢启动。默认链接没有明确提速。调试字符串偏移原型完整保留产物，但链接耗时增加。所有原型作为证据留存。 [决策矩阵](OPTIMIZATION_DECISION_MATRIX.csv)

## 设备验收和产品合入

Phase 14 已将目标新 QB 设备绑定至发布内核与 RPM，正常启动，59/59 模块文件匹配，`kdbus` 已加载为 `live`。可读日志未显示相关加载或符号解析错误，完整 kernel journal 受权限限制。Phase 15 已找到和目标模块同版本的原生 `kdbus-test` 及匹配 UAPI。Phase 16A 主机端八个监管场景和四个模拟 bus 检查通过，ARM QEMU 自检通过。Phase 16B 设备功能暂缓，五项真实用例执行数为 0。测试期设备日志、产品 IPC 的实际 kdbus transport 以及可比新旧 QB 功能基线仍无完整证据。 [设备准入与模块身份](history/phase14_product_runtime_acceptance/PHASE14_RUNTIME_REGRESSION_REPORT.md) · [测试可行性](history/phase15_functional_test/KDBUS_FUNCTIONAL_TEST_FEASIBILITY.md) · [Phase 16 实际执行状态](history/phase16_functional_regression/PHASE16_KDBUS_FUNCTIONAL_SUMMARY.json)

产品合入需要获批的设备功能证据及日志、清理结果，以及 Kernel Owner 接受当前 GCC 覆盖范围和构建代价，由 PM 与 Kernel Owner 决定。正常发布作业的历史 E4 记录缺口仍随严格验收保留。本文件基于现有归档结项。 [当前门槛](history/phase16_functional_regression/PRODUCT_MERGE_UPDATED_GATE_MATRIX.csv) · [完整证据索引](EVIDENCE_INDEX.md)
