# 归档执行摘要 · LLD-KERNEL-001

**工程验收完成，状态为 `CLOSED_ENGINEERING`。Side-effect 专项已结束。** PM 保留 LLVM 22.1.8 的共享 `libLLVM` 架构、默认重定位格式和现有 Debug String Merging。Phase 16A 主机准备完成，Phase 16B 设备功能执行暂缓，产品合入及 Kernel Owner 审批保持 `PENDING`。 [最终结项摘要](FINAL_KERNEL_LLD_SUMMARY.md) · [最新产品门槛](history/phase16_functional_regression/PRODUCT_MERGE_UPDATED_GATE_MATRIX.csv)

| 固定 A/B 指标 | BFD | LLD | 差异 |
| --- | ---: | ---: | ---: |
| `kdbus.o` | 2,505,192 Bytes | 1,998,564 Bytes | −506,628 Bytes（20.22%） |
| 已剥离 `kdbus.ko` | 162,584 Bytes | 161,292 Bytes | −1,292 Bytes（0.79%） |
| 默认链接墙钟中位数 | 5.647 ms | 11.878 ms | +6.231 ms（+110.33%） |
| 默认链接进程 Peak RSS 中位数 | 7,700 KiB | 53,348 KiB | +45,648 KiB（+592.83%） |

去重的 `.debug_str` 占中间对象净减少量约 99.91%，最终文件少 81 个冗余 ARM 数据映射符号。原有有效区域边界、代码、重定位及静态 ABI 通过核验。三组真实 GCC/BFD A/B 各有七个模块逐字节一致，适用范围是 RPi4 ARMv7l 非 RT。 [逐节归因](history/phase13_final_acceptance/INTERMEDIATE_SIZE_ATTRIBUTION.csv) · [GCC 兼容性](history/phase12_controlled_benchmark/GCC_COMPATIBILITY_REPORT.md)

共享依赖及其动态装载路径主导额外 RSS，并贡献启动耗时。调试字符串合并是另一项已证实的耗时来源。组件静态版与专用 DSO 以混合 PSS 和体积换单次提速。RELR 缩小库但拖慢启动。偏移查询原型保留产物而耗时增加。八核限制下小型链接的 `--threads=1` 收益 13.82%，范围限于该实验。设备运行内存和性能没有量测结论。 [根因摘要](SIDE_EFFECT_ROOT_CAUSE_SUMMARY.md) · [全部候选决策](OPTIMIZATION_DECISION_MATRIX.csv)

旧 QB 的中间链接仍为 `BFD_PATH_POSSIBLE`，新 QB 两步链接均为 E3，直接 E4 属于 Phase 12 受控本地作业。严格验收为 `CONDITIONAL_PASS`。Phase 14 证实目标设备正常启动、59/59 模块匹配 RPM、`kdbus` 状态为 `live`。Phase 16 的真实设备用例执行数为 0。 [工程与发布证据](MASTER_REPORT.md) · [完整证据索引](EVIDENCE_INDEX.md)
