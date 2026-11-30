# LLD Side-effect 最终根因摘要

PM 已结束优化专项，保留 LLVM 22.1.8 共享 `libLLVM`、默认动态重定位格式和现有调试字符串合并。Phase 12 的正式对照为固定 RPi4 ARMv7l 非 RT 的 `kdbus.o -r` 链接，默认中位耗时 **5.647 → 11.878 ms**，Peak RSS **7,700 → 53,348 KiB**。下文的诊断和原型各有自己的对照，数值分别解释对应负载。 [Phase 12 正式基线](history/phase12_controlled_benchmark/LINKER_BENCHMARK_SUMMARY.csv) · [全部方案决定](OPTIMIZATION_DECISION_MATRIX.csv)

## 已证实的路径级根因

| 路径 | 实验与结论 | 证据限制 |
| --- | --- | --- |
| `libLLVM.so.22.1` 及传递依赖 | 实际载荷的 DSO 为 83,596,248 Bytes。BFD 只预装载该 DSO 的对照中，完整链接耗时 5.757 → 9.956 ms，Peak RSS 7,458 → 45,884 KiB，输出逐字节一致。此干预保留原 BFD 算法，直接显示装载路径的成本 | 同时引入传递依赖、loader 重定位与初始化。无法按每个依赖或每项启动操作扣除历史正式差额 |
| 动态重定位和驻留页 | 实际载荷的 loader 统计中，LLD 动态重定位计时约 577,811 cycles，BFD 约 26,870 cycles。最大观测快照中 `libLLVM` 约 34,900 KiB RSS，占同口径观测差额约 79%，对应 PSS 18,078 KiB、Private Dirty 1,256 KiB | loader 与目标 ARM 对象使用不同重定位路径。快照可能漏掉瞬时峰值，RSS、PSS 与 Private Dirty 各自使用其统计口径 |
| `.debug_str` 合并 | 在复制的 19 个对象中取消本节合并资格，固定 LLD 单线程耗时 11.232 → 7.911 ms，Peak RSS 减 606 KiB。输出增加 506,148 Bytes。BFD 同类 placebo 的耗时区间跨零。证据支持开销落在拆分、去重和后续写出与重定位路径 | 诊断输出形态改变。该干预的 506,148 Bytes 与正式 A/B 的 `.debug_str` 去重归因 506,147 Bytes 来自不同对照。两个诊断路径没有共同的可加基线 |
| 线程设置 | 八核限制下固定小型链接显式 `--threads=1` 从 12.920 降至 11.134 ms（13.82%），Peak RSS 46,952 → 47,580 KiB，产物相同。已识别工作线程栈约 72 KiB RSS。限制 allocator arena 的 RSS 变化区间跨零 | 线程创建、扫描、调度、同步的独占成本未量化。固定 `-r` 工作负载结论不能外推到大型链接或整包吞吐 |

采集包括 Time Trace、glibc loader 追踪与统计、BFD 函数计时、`ptrace` 入口及退出、`smaps`、分配请求。目标 ELF 解析、符号处理和输出有各自的观测 scope，ARM 重定位独占时长未分离。Scope 存在嵌套和线程重叠。动态库及合并诊断采用不同对照，不能将 4.199 ms 与 3.322 ms 相加解释历史正式差额。分配插桩只统计成功请求，不能用作活跃 heap 或 allocator 保留内存的估计。 [原根因报告](side-effect-analysis/LLD_SIDE_EFFECT_ANALYSIS_REPORT.md) · [时间分解](side-effect-analysis/LLD_TIME_BREAKDOWN.csv) · [内存分解](side-effect-analysis/LLD_MEMORY_BREAKDOWN.csv) · [预加载数据](side-effect-analysis/public-evidence/loader-contrast-summary.csv) · [单变量诊断](side-effect-analysis/public-evidence/targeted-summary.csv)

## 原型区分了哪些收益可以保留

- **轻量链接。** 同源 SDK 中，LLD 组件静态链接和 LLD-only DSO 让单进程固定链接分别快 22.07%、9.56%，Peak RSS 分别高 14.80%、16.54%。4 Clang + 4 LLD 退出前混合 PSS 分别高 31.94%、27.09%，运行工具链安装文件分别增加 37.05%、34.45%。两者的自然混合批次中位耗时改善区间跨零。66 项兼容性和固定产物核验通过。共享架构保留。 [实验报告](side-effect-analysis/lightweight-linkage/LLD_LIGHTWEIGHT_LINKAGE_REPORT.md)
- **共享启动和 RELR。** 归档 Tizen DSO 有 86,350 个相对重定位、4,032 个 `GLOB_DAT`、361 个 `JUMP_SLOT` 和 50,085 个动态导出，说明相对改写与名称解析均存在。两套 loader 的 RELR 探针通过。同一批 211 个 SDK 组件的 A/B 保留 194,622 次动态重定位操作和导出 ABI，重定位表从 4,670,928 降至 729,792 Bytes。DSO 减少 3,940,944 Bytes，混合 PSS 降 2.05%，但启动中位耗时增 5.63%，固定链接未见明确提速。66 项兼容性通过，保留默认重定位格式。 [启动报告](side-effect-analysis/shared-startup/SHARED_LLVM_STARTUP_REPORT.md) · [ELF 与导出审计](side-effect-analysis/shared-startup/public-evidence/elf-relocation-abi-audit.json)
- **调试字符串偏移查询。** 固定链路测到每次 65,005 次 `.debug_str` piece 查找，64,986 条调试重定位引用节符号。相邻精确 offset 重复仅 78 次。上游 #187916 的非节符号预解析不覆盖这批引用。仅调整偏移二分的原型将默认链接 13.790 → 14.425 ms（+4.61%），Peak RSS 增 246 KiB，PSS 差异区间跨零。44 项通用加 12 项调试夹具通过，DWARF、重定位和映射符号核对通过，固定 `kdbus.o`、BTF 后的模块与 Phase 12 逐字节一致。现有合并实现及 506,147 Bytes 的去重收益保留。 [原型及证据](side-effect-analysis/debug-string-optimization/DEBUG_STRING_MERGING_REPORT.md)

## 证据限制与未验证假设

- 精确 Tizen accelerator 的编译、链接命令和同版本发布开发包有缺口。归档载荷旁的 `llvm-config` 说明 Release、关闭 assertions、四个 targets。历史 SRPM 有 ThinLTO 和 `clang-22` BOLT 路径，未绑定到实际载荷。轻量链接、RELR 和偏移原型是同源 SDK 受控实验，发布优化级别、ThinLTO、PGO、BOLT 和原型在发布配置下的效果仍无直接证据。 [载荷配置和采集能力](side-effect-analysis/public-evidence/toolchain-and-capability.json)
- 上游按能力探测 `-Bsymbolic-functions` 与 `-fno-semantic-interposition`。本轮未分别移除或新启用。全局隐藏符号或改变导出范围需要先建立 C++、插件及其他工具的 ABI 消费者边界。PGO、调整 ThinLTO、BOLT 和布局优化无已量化收益。 [共享启动候选排名](side-effect-analysis/shared-startup/SHARED_LLVM_CANDIDATE_RANKING.csv)
- 已确认 piece 元数据重复扫描及缓存哈希。预分桶、分配容量调整、扫描融合和稀疏偏移索引停在可行性评估，缺少同输入性能收益。当前 perf 权限限制阻止栈采样及硬件计数归因。默认 RSS、退出时点 PSS、单板目标运行内存及真实流水线峰值应分别解读，后两项未测得优化收益。 [拆分、哈希和偏移分析](side-effect-analysis/debug-string-optimization/DEBUG_STRING_MERGING_REPORT.md) · [完整证据和限制](EVIDENCE_INDEX.md)
