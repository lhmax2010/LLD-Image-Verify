# PM Review · kdbus 链接器性能优化提案

优先做工具链侧的小范围原型。新增证据将两种问题分开：大型 `libLLVM` 依赖主导驻留内存并带来启动成本，`.debug_str` 合并路径对完整链接耗时有显著增量。Phase 12 的尺寸收益与 Phase 13 的小工作负载线程收益均有原始证据。 [根因报告](LLD_SIDE_EFFECT_ANALYSIS_REPORT.md)

| 优先级 | 可验证方案 | 预期量级及风险 |
| --- | --- | --- |
| 1 | 为原生 accelerator 的 ELF LLD 构建同版本组件链接或更小 DSO 变体。固定编译器、flags、targets、glibc、源提交与 RPM 环境，只改变 LLVM linkage。先比较组件链接、共享基线的 malloc 与 dso 足迹及输出，再决定是否工程化 | BFD 预装载干预量级为约 +4.2 ms、+37.5 MiB，LLD 峰值快照 `libLLVM` 自身约 34.1 MiB RSS。这些是成本量级，实际移除收益需对照验证；代码可能迁移到更大的 LLD ELF，静态组件还可能损失与 Clang 的共享页。监测 PSS、包大小、冷启动、并发、ABI、LTO/ThinLTO、plugin 以及其它 target |
| 2 | 对 `.debug_str` 的 split、字符串驻留和输出偏移索引做窄范围 LLD 原型。以现有去重规则、偏移匹配和 Kbuild 可观察输出为约束，可先测减少短寿命分配、重复扫描和每项写出查询 | 去掉合并资格在单线程诊断中回收 3.322 ms 与 606 KiB，规模为可参考的路径差别；保留合并能回收的比例尚未测量。禁用合并会增加 506,148 Bytes 并改变调试结构，不能作为直接产品建议。须过 DWARF、映射符号、重定位和实物 ELF 字节等价门禁 |
| 3 | 在独立试验的构建编排中对已识别的小 `-r` 作业限定 `--threads=1`，保持其它任务原配置 | Phase 13 在等八核限制下改善 13.82%，输出相同，RSS 中位数增加 628 KiB。适用目标仅本类负载；大型链接可能损失吞吐。比较不同目标大小、并发队列和 P95 后再决定 rollout |
| 4 | 等拿到精确 accelerator 的 CMake cache、编译/链接命令和同源构建后，逐项测试 `-O2/-O3`、工具自身 ThinLTO、PGO；若 loader 仍是热点，再检查可兼容的重定位压缩与启动布局 | 当前没有可归因的收益数字。重定位压缩可缩小表的读入量，重定位目标页仍可能变脏。PGO/BOLT 需要代表性训练，工具、传递依赖和输出需精确验证；编译开销、可复现性和加载器兼容性都是门槛 |

本轮不推荐调 `arena_max`，其 RSS 置信区间跨零；精确载荷的 `-O0` 检查仍执行 `.debug_str` 合并。把不同干预结果相加无法预测合并收益。 [分配与 flags 原始结果](public-evidence/targeted-summary.csv) · [`-O0` 输出](public-evidence/optimization-flag-diagnostic.json)

建议 PM 决定是否授权只构建加速器工具组件的原型。检查门槛为每项干预在同输入的配对 wall/P95、RSS/PSS 上有可复现改善，保留 LLD 参考输出及此前已审核的大小、重定位和 ABI 证据。首次扩大到更多对象前，先在受管 profiling 宿主复核启动和 ARM 重定位独占时间，并按小型、较大和并发场景划定适用范围。
