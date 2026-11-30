# PM Review · LLVM LLD 链接方案建议

**本轮选择维持共享 `libLLVM`。** 两个原型均降低启动和单进程链接时间，但均与减少 RSS、控制混合构建内存的目标冲突。组件版和专用 DSO 保留为实验分支设计证据。 [完整评估](LLD_LIGHTWEIGHT_LINKAGE_REPORT.md)

| 方案 | 可用范围与已测代价 | PM 建议 |
| --- | --- | --- |
| Shared | 固定 `kdbus.o` 13.139 ms，Peak RSS 50,684 KiB；4+4 PSS 143,776 KiB。Clang 与 LLD 使用同一 `libLLVM` | 推荐保持默认，作为后续对照 |
| Component | 固定样本快 22.07%，Peak RSS 增加 14.80%，4+4 PSS 增加 31.94%，运行工具链增加约 128.64 MiB | 保留独立 LLD 可局部采用的工程证明。仅当未来独立、延迟优先的作业有明确内存和磁盘预算时再评估 |
| LLD-only DSO | 固定样本快 9.56%，Peak RSS 增加 16.54%，4+4 PSS 增加 27.09%，工具链增加约 119.63 MiB | 独立 SONAME 和导出 closure 可构建并通过测试。当前原型不推荐纳入默认运行包 |

下一项可验证优化应保持共享文件身份，优先在相同 LLVM 发布配置上试验减少 startup 动态符号解析或调整共享库布局。若精确 Tizen 静态组件和 LLVM 构建记录可取得，再用四 target 发布配置复跑同样的冻结对象，并保留 Clang/LLD 混合并发 PSS、Private Dirty、实构建峰值和安装大小门槛。共享库布局、symbol visibility、RELR、编译 profile 或更窄的组件 closure 都属于待验证方案，当前没有可归因的收益承诺。

发布门槛应同时覆盖性能、内存和兼容性：代表性作业的 P95，单进程与混合构建的内存，工具链安装大小，以及本轮已通过的原生、动态消费者、LTO/ThinLTO 和 `kdbus.o` 比较。任何后续原型仍需保留 `.debug_str` 合并与既有 ABI 证据。 [原始性能](LLD_LINKAGE_BENCHMARK_RAW.csv) · [进程并发快照](LLD_LINKAGE_COHORT_RAW.csv) · [可复验兼容性](LLD_LINKAGE_COMPATIBILITY_MATRIX.csv)
