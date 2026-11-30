# LLVM LLD 22.1.8 · Lightweight linkage A/B

**建议保留共享版作为默认。** 在同源构建中，组件静态版将固定 `kdbus.o` 默认链接中位耗时从 **13.139 降至 10.239 ms（22.07%）**，但 Peak RSS 从 **50,684 增至 58,184 KiB（14.80%）**，4 Clang + 4 LLD 的同点 PSS 增加 **31.94%**。专用小 DSO 原型也缩短单次链接，同时增加混合 PSS 和工具链体积。两者都通过本轮兼容性范围，排序依据是启动、链接时间和整体内存的实测取舍。 [推荐方案](LLD_LINKAGE_RECOMMENDATION.md)

## 构建可行性与对照边界

LLD 子树可以单独设定 `LLVM_LINK_LLVM_DYLIB=OFF`。LLVM 的工具和库规则按该变量选择 `LLVM` 共享目标或组件库。局部开关须覆盖 LLD 后端库及 driver；单独在最终 driver 传 `DISABLE_LLVM_LINK_LLVM_DYLIB` 仍可能通过后端库的链接接口引入 `LLVM`。此次用独立 `lld` driver 做实验，Clang 与其他工具由同一 SDK 原样提供。集成时应确认 `LLVM_TOOL_LLVM_DRIVER_BUILD`，该模式可把工具接入共用 driver，需单独验证范围。 [AddLLVM](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.8/llvm/cmake/modules/AddLLVM.cmake) · [AddLLD](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.8/lld/cmake/modules/AddLLD.cmake) · [LLD driver](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.8/lld/tools/lld/CMakeLists.txt)

- **A · Shared** 使用上游 `llvmorg-22.1.8` LLD 源码与 apt.llvm.org 的同版本 LLVM 共享库。**B · Component** 使用同一 SDK 的静态组件和 A 的同一批 `.o` 与 `liblld*.a`。A 编译 119 个 translation units；B 仅执行生成的链接命令。125 个对象和后端归档的摘要逐项一致。CMake 的 B 生成配置有 78 条编译命令传入额外的 SDK include，这些命令没有执行。实际 LLD 编译统一为 Release、Clang 22.1.8、`-O3 -DNDEBUG`，未为 LLD 编译加入 LTO/PGO。 [构建配置](LLD_LINKAGE_BUILD_CONFIG.json) · [对象清单](public-evidence/lld-common-objects.SHA256SUMS)
- **C · LLD-only DSO** 用同一组件 closure 和 753 个来自 LLD 引用的符号根构造 `libLLVMForLLD.so.22.1`，保留独立 SONAME 和受限导出。175 个组件归档参与链接，生成 **125,443,776 Bytes** DSO，独立库比同 SDK 原 `libLLVM` 小约 16.0%。Clang 仍使用原 `libLLVM`，因此安装树保留两份 LLVM 实现。在相同共享库里通过 `LLVM_DYLIB_COMPONENTS` 全局裁剪会影响其他消费者，属于不同方案。 [原型证据](public-evidence/small-dso.closure.json) · [LLVM DSO 构建规则](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.8/llvm/tools/llvm-shlib/CMakeLists.txt)
- **发布环境边界。** 历史 Tizen 快照的 x86-64 LLVM 运行与开发包下载返回 404，采用用户允许的同源重建方案。相同 LLVM SDK 支持 22 个 targets，与旧 accelerator 的 X86、ARM、AArch64、BPF 四 target 配置不同；宿主 loader 和 SDK 组件构建选项也有差异。各组复用同一 SDK、Phase 12 冻结输入、响应、ARM 内核 SDK 和计时器。结果适用于本轮 A/B/C，不能用来预测精确 Tizen 发布版收益。 [先前发布载荷](../public-evidence/toolchain-and-capability.json) · [本轮复验方法](REPRODUCE.md)

## 单进程与安装体积

| 指标 | A Shared | B Component | C LLD-only DSO |
| --- | ---: | ---: | ---: |
| `--version` wall 中位 / P95，ms | 6.623 / 7.628 | 4.177 / 5.073 | 5.103 / 6.074 |
| 默认 kdbus wall 中位 / P95，ms | 13.139 / 19.770 | 10.239 / 13.448 | 11.883 / 14.067 |
| `--threads=1` kdbus wall 中位 / P95，ms | 12.597 / 13.868 | 9.752 / 11.029 | 11.283 / 12.582 |
| 默认 kdbus `wait4` Peak RSS 中位，KiB | 50,684 | 58,184 | 59,066 |
| 4 CPU 默认 kdbus 退出前 RSS / PSS / Private Dirty，KiB | 50,268 / 45,903 / 6,074 | 56,858 / 52,717 / 5,852 | 58,068 / 53,899.5 / 10,576 |
| `--version` loader 启动周期中位 | 1,000,011 | 556,301 | 579,403 |
| `--version` loader 自报符号 / 相对重定位数 | 14,409 / 195,147 | 2,450 / 198,263 | 2,573 / 182,623 |
| LLD ELF 自身动态重定位记录 | 10,017 | 181,911 | 10,017 |
| LLD 文件大小，Bytes | 6,388,312 | 141,276,496 | 6,388,312 |
| 运行工具链树大小，Bytes | 364,097,199 | 498,985,383 | 489,540,975 |

48 个配对块使用 CPU 4–7。默认 kdbus wall 的 B 改善为 22.07%（95% CI 17.40%–27.30%），C 为 9.56%（6.74%–16.65%）。RSS 分别增加 7,500 和 8,382 KiB。宿主 loader 的符号重定位和启动周期下降；B 的相对重定位数略增，主要 LLVM 代码及其重定位进入 LLD ELF，故 ELF 自身的动态重定位记录大增。这与 loader 处理全依赖的统计口径不同。`--version` 用于启动代理，包含 exec、初始化和退出。 [原始 Benchmark](LLD_LINKAGE_BENCHMARK_RAW.csv) · [分位数与区间](LLD_LINKAGE_BENCHMARK_SUMMARY.csv) · [动态依赖统计](public-evidence/dynamic-linkage.json)

运行工具链体积实测普通文件并对硬链接去重，保留相同的 Clang、资源目录、LLVM 运行包及别名。B 比 A 增加 **134,888,184 Bytes（37.05%）**，C 比 A 增加 **125,443,776 Bytes（34.45%）**。开发静态库、操作系统依赖和压缩 RPM 开销在该口径外。 [包树体积](public-evidence/toolchain-sizes.json)

## 并发常驻与共享

| 退出前同点 PSS 中位，KiB | A Shared | B Component | C LLD-only DSO |
| --- | ---: | ---: | ---: |
| 2 LLD | 52,571.5 | 64,951 | 60,167 |
| 4 LLD | 65,431.5 | 78,941 | 72,188 |
| 8 LLD | 90,444 | 104,616.5 | 95,387 |
| 2 Clang + 2 LLD | 104,123.5 | 147,112 | 143,910.5 |
| 4 Clang + 4 LLD | 143,776 | 189,698 | 182,718.5 |
| 4 Clang 对照 | 111,445.5 | 111,449 | 111,452.5 |

4+4 的 PSS 增幅为 B 31.94%（95% CI 31.60%–32.31%），C 27.09%（27.00%–27.20%）。A 的 Clang 和 LLD 使用同一个 `libLLVM` 文件映射。B 的 4 个 LLD 的可执行映射共占约 **61,013 KiB PSS**，C 的 LLD-only DSO 占约 **47,699 KiB PSS**，而两组 Clang 仍使用原 `libLLVM`。在 A 中，仅 LLD 部分的 `libLLVM` PSS 约 **24,935 KiB**，其页面与同批 Clang 分摊。4+4 的组 Private Dirty 分别为 78,686、77,776、77,108 KiB，小幅私有脏页下降伴随更高的 PSS，组开销差异主要落在驻留的可执行文件与 DSO。 [映射归因](public-evidence/resident-image-attribution.csv) · [并发原始数据](LLD_LINKAGE_COHORT_RAW.csv)

自然并发测量里，8 LLD 批次中位从 20.872 ms 降至 B 的 18.565 ms、C 的 18.813 ms。4+4 中位为 64.273 / 64.621 / 64.514 ms，候选改善的区间均跨零。16 个自然并发块的 P95 受个别长尾样本影响，保留原样，不据此作混合负载尾延迟承诺。内存为独立的退出前同点实验，每组 8 次，仍需在生产构建的真实并发调度下衡量峰值。 [并发统计](LLD_LINKAGE_COHORT_SUMMARY.csv) · [Linux PSS 定义](https://docs.kernel.org/6.6/filesystems/proc.html)

## 能力核验

三组各通过 22 个检查，共 **66/66**。固定 `kdbus.o` 在三组及 Phase 12 发布参考间逐字节一致，SHA-256 为 `e5b8c3d1bcb0b9ddc180c842269c435ffc95840831ad75c313ba3f42682b7c99`。`.debug_str` 保持原有合并行为。ARMv7l、AArch64、x86-64 均覆盖原生 `ET_REL`、`ET_EXEC`、`ET_DYN`，以及 Full LTO、ThinLTO 生成的 executable 和 shared library。ARM/AArch64 在 QEMU 运行，执行文件和通过测试 DSO 的动态消费者均返回预期 `42`。三种链接方案间 ELF 与消费者摘要一致。该矩阵没有覆盖任意第三方 LTO 插件兼容性、所有 target ABI 或完整镜像。 [兼容性矩阵](LLD_LINKAGE_COMPATIBILITY_MATRIX.csv) · [kdbus 固定输出](public-evidence/kdbus-output-identity.json)
