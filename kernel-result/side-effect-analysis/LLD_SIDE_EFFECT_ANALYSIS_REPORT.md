# kdbus `-r` 链接 · LLD 耗时与峰值 RSS 根因分析

**最大 RSS 来源是加速版 LLD 装载的 `libLLVM.so.22.1`。耗时有两项已独立验证的来源：该共享库及其加载路径，以及 `.debug_str` 合并路径。** 用同一个 `libLLVM` 对 BFD 做单变量预装载，完整链接增加 **4.199 ms、38,426 KiB**，BFD 输出逐字节一致。在另一组固定单线程的 LLD 诊断中，关闭派生对象的 `.debug_str` 合并资格缩短 **3.322 ms（29.57%）**，同时输出增大 **506,148 Bytes**。两项干预的对照条件不同，数值不能直接相加或回填到 Phase 12 的总差额。 [加载对照](public-evidence/loader-contrast-summary.csv) · [调试字符串对照](public-evidence/targeted-summary.csv)

## 测量范围与可行性

- Phase 12 的正式默认结果仍为 **5.647 → 11.878 ms（+110.33%）** 和 **7,700 → 53,348 KiB（+592.83%）**。Phase 13 等八核实验中，`--threads=1` 相对 LLD 默认缩短 13.82%，Peak RSS 由 46,952 增至 47,580 KiB，输出摘要相同。原 160 条测量和六模式线程矩阵均直接复用。 [Phase 12 基线](../history/phase12_controlled_benchmark/LINKER_BENCHMARK_SUMMARY.csv) · [Phase 13 线程证据](../history/phase13_final_acceptance/LINKER_THREAD_PERFORMANCE_REPORT.md)
- 新诊断复用 GNU BFD 2.43、LLVM LLD 22.1.8、实际 x86-64 加速载荷、Phase 12 计时器、隔离环境和固定 ARMv7l ET_REL 输入。每次核对 19 个对象与原响应文件顺序、工具摘要及参考输出。32 个随机成对块用于各新对照；完整链接行是同块校准，原长期基准不重跑。诊断中仅对复制的对象改写 `.debug_str` 标志，基线副本产生原链接输出。 [复验方法](REPRODUCE.md) · [变体摘要](public-evidence/derived-inputs.json)
- 可执行的采集包括 LLD Time Trace、动态 loader 统计、BFD 函数计时、`ptrace` 入口/出口及过程中 `/proc` 内存快照，以及分配请求插桩。`perf stat -e task-clock` 和 `perf record -e cpu-clock:u` 均被 `perf_event_paranoid=4` 拒绝。CPU 栈样本、精确函数热点和微架构计数仍待可用宿主。 [采集能力](public-evidence/toolchain-and-capability.json) · [Linux perf 权限说明](https://www.kernel.org/doc/html/latest/admin-guide/perf-security.html)

## 耗时分解

| 观测边界 | BFD | LLD | 解读 |
| --- | ---: | ---: | --- |
| `--version` 启动代理，32 对 | 0.876 ms | 5.175 ms | 全进程包含 exec、装载、初始化、版本分支和退出。差 4.299 ms |
| 同轮完整 `-r`，32 对 | 5.726 ms | 11.370 ms | 差 5.644 ms，启动代理差约为同轮完整差的 76%，仅作量级参考 |
| glibc loader 启动，12 次每模式 | 75,310 cycles | 654,727 cycles | loader 自报时钟。应用入口前的已计时部分 |
| loader 装载对象 / 动态重定位 | 22,997 / 26,870 cycles | 44,304 / 577,811 cycles | LLD loader 增量主要落在动态重定位计时；相对重定位数 6,781 → 97,269。此处为宿主 ELF 库重定位 |
| 目标 ELF 输入 | 格式识别 0.592 ms | 加载 0.141 ms，解析 0.112 ms | BFD `bfd_check_format_matches` 包含多次探测；两边事件边界各自定义 |
| 符号处理 | `bfd_elf_link_add_symbols` 0.090 ms | `Add local symbols` 0.017 ms，`Add symbols to symtabs` 0.010 ms | 均为可观测范围；初始化和符号解析可包含在其它范围内 |
| ARM 目标重定位和写出 | `bfd_link_check_relocs` 0.039 ms，`bfd_elf_final_link` 3.107 ms | `Write sections` 2.827 ms，`Write output file` 3.100 ms | BFD 最终输出和 LLD 写出均包含多个动作。纯 ARM 重定位写出时间未独立定量 |
| Merge / Split | BFD `-r` 的同样标志干预 wall 变化 -0.003 ms，区间跨零 | 默认 Merge/finalize 0.859 ms，Split 0.551 ms | LLD scope 为包容时间；BFD placebo 输出哈希因派生输入标志改变，大小保持一致 |

Time Trace 的 `ExecuteLinker` 中位数为 5.459 ms，记录于应用内部。Scope 可能嵌套或跨线程，`Write sections` 已包含在 `Write output file` 内。BFD 数值来自独立运行的导出符号插桩。两类插桩各自解释同一工具内的阶段，不能用于把历史 wall time 分成可相加的桶。 [耗时细表](LLD_TIME_BREAKDOWN.csv) · [原始计数摘要](public-evidence/timing-probes.csv) · [LLVM 22.1.8 写出实现](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.8/lld/ELF/Writer.cpp)

### 两项已证实的耗时来源

1. **动态依赖装载路径。** 在 BFD 中只加入精确同字节的 `libLLVM.so.22.1`，两组均用相同的小型 exec 包装，避免大库预先进入计时父进程。完整链接 5.757 → 9.956 ms，增加 4.199 ms（相对增幅 95% CI 65.02%–86.71%）；版本代理增加 4.418 ms。完整链接效果约为该组 BFD→LLD 差值的 78%。干预包含 `libLLVM` 的传递依赖、重定位和初始化，当前没有逐依赖的时间拆分。 [配对数据](public-evidence/loader-contrast.csv) · [动态依赖](public-evidence/dynamic-dependencies.csv)
2. **`.debug_str` 合并路径。** 固定 LLD `--threads=1`、对象顺序、响应路径、有效负载和输出路径，在诊断用副本中只清除 19 个 `.debug_str` 节头的 `SHF_MERGE|SHF_STRINGS`。Wall 从 11.232 降至 7.911 ms，改善 29.57%（95% CI 25.88%–31.10%）。同一干预下 Time Trace 的 Split 0.692 → 0.009 ms，Merge/finalize 0.859 → 0.041 ms，Write sections 3.087 → 1.705 ms，Parse 约 0.108 ms，支持开销集中于拆分、去重处理及其后续写出路径。输出从 1,998,564 增至 2,504,712 Bytes，变体仅用于诊断。独立单次 `-O0` 检查仍保留 split 与 merge scope，且输出摘要与基线一致。 [单变量数据](public-evidence/targeted-summary.csv) · [`-O0` 检查](public-evidence/optimization-flag-diagnostic.json) · [LLVM 22.1.8 `-r` 合并逻辑](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.8/lld/ELF/InputFiles.cpp#L656)

线程设置是 Phase 13 已验证的性能因素。线程创建、并行调度、同步的各自耗时与交互量仍待取证。完整的 BFD/LLD ARM 重定位和独占符号处理时长保留为未分离。

## 峰值 RSS 分解

| 项目 | BFD RSS KiB | LLD RSS KiB | 解释 |
| --- | ---: | ---: | --- |
| 可执行文件入口，动态 loader 初始化后 | 2,132 | 37,962 | LLD 已多 35,830，kdbus 对象映射尚未建立；`libLLVM` 本身已驻留 32,324 |
| 最大采样快照总量 | 7,644 | 51,916 | 同一方法下的差为 44,272。分别取四次诊断运行最大观测快照的中位数 |
| `libLLVM.so.22.1` | 0 | 34,900 | 约占上述快照差额 79%；同一快照口径的中位 PSS 18,078、Private Dirty 1,256 KiB |
| 其他运行库 / loader | 3,334 | 3,868 | 运行库映射按路径归组 |
| 链接器可执行文件映射 | 910 | 5,884 | 约 +4,974 KiB |
| 输入 / 输出文件映射 | 0 / 0 | 2,556 / 1,888 | BFD 观测时点未保留该分类的文件映射；其对象缓冲仍可计入匿名内存 |
| `[heap]` / 其余匿名映射 | 2,040 / 1,336 | 1,188 / 1,558 | `[heap]` 只包括 brk 区；匿名映射包含分配与其它用途 |
| 已定位工作线程栈 | 0 | 72 | 默认五个栈共预留约 40,960 KiB 虚拟地址；按同一次 trace 的栈指针匹配，驻留量很小 |

分类使用 `smaps` RSS、PSS、Private Dirty 和映射大小。周期快照可能跳过瞬态峰值，且内核 `wait4`/`VmHWM` 计数与逐页扫描的 `smaps` 精度不同；表中单列了两套指标。分类中位数分别聚合，可能与总中位数略有舍入差异。共享页在进程 RSS 中完整计入，PSS 按当时共享状态分摊。PSS 变化不可直接用于估计并发构建的物理内存。 [内存细表](LLD_MEMORY_BREAKDOWN.csv) · [逐次快照聚合](public-evidence/memory-snapshots-aggregated.csv) · [Linux `smaps` 统计语义](https://docs.kernel.org/6.6/filesystems/proc.html)

- **共享依赖是因果来源。** BFD 加载同一 DSO 后完整链接 Peak RSS 7,458 → 45,884 KiB（+38,426 KiB）；同块 LLD 为 54,704 KiB。干预复现该 cohort 差额约 81%。入口的 DSO 驻留从 LLD 入口快照和 BFD 预加载快照两条证据独立可见。这个实验测得增加依赖的边际效果，尚未实测替换 LLD 共享链接方式的收益。 [预装载结果](public-evidence/loader-contrast-summary.csv)
- **调试合并提高分配需求，影响较小的 RSS 部分。** 在无计时的 malloc/calloc/realloc 插桩中，`libLLVM` 直接调用点累计成功请求 2,885,708 → 358,548 Bytes，减少 2,527,160 Bytes。派生对象干预使未插桩 Peak RSS 减少 606 KiB（95% CI 1.06%–1.29%），同期间 `.debug_str` 之外的工作和输出页仍存在。分配统计仅覆盖成功的拦截调用，含重复 realloc 请求，未对存活对象、allocator cache 和每个内部容器作归因。 [分配样本](public-evidence/allocation-requests.csv) · [干预统计](public-evidence/targeted-summary.csv)
- **线程栈和 arena 数量不是 RSS 的主要解释。** Phase 13 单线程仍有高峰值；本轮把 glibc `arena_max` 限为 1，Peak RSS 中位数只变动 -94 KiB，区间跨零，输出摘要相同。仅凭这个对照无法排除所有 allocator 保留行为。 [arena 单变量](public-evidence/targeted-summary.csv) · [历史线程结果](../history/phase13_final_acceptance/LINKER_THREAD_PERFORMANCE_REPORT.md)

## 构建配置及仍待验证项

实际载荷来自 `clang-accel-x86_64-armv7l-0.4-2.3.armv7l.rpm`，运行的是 x86-64 原生动态 ELF，输出为 ARM ET_REL。BFD 使用历史恢复的另一版 accelerator 载荷。同 RPM 中 x86-64 `llvm-config` 返回 LLVM 22.1.8、CMake、`Release`、assertions `OFF`，目标为 X86、ARM、AArch64、BPF。准确的 `DT_NEEDED` 证实该 LLD 直接加载 `libLLVM.so.22.1`，文件约 80 MiB。`llvm-config --cxxflags` 反映消费者编译参数，发布 ELF 无可用 `.GCC.command.line`；无法凭这些信息确认实际 LLD 的 `-O2/-O3`、构建 ThinLTO、PGO 或 BOLT 状态。 [制品身份和配置](public-evidence/toolchain-and-capability.json)

已归档的 `llvm-22.1.8-1.6.src.rpm` recipe 显示 x86-64 Release 和 armv7l MinSizeRel 分支、ThinLTO 配置及特定 `clang-22` BOLT 路径。该 recipe 与本轮加速器载荷没有精确绑定，只能用于后续对照设计。当前精确 recipe 和公开构建日志请求未能取得。LLD Time Trace 中 `LTO` scope 仅约 33 µs，固定输入是 ELF 对象；这个 scope 不提供 LLD 自身构建选项的证据。未做 native ARM/QEMU 与 accelerator 的配对性能实验，故也未对加速模式的独立收益作估计。 [历史 recipe](https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Base-Toolchain/tizen-base-toolchain_20261119.042539/repos/standard/source/llvm-22.1.8-1.6.src.rpm) · [Time Trace 数据](public-evidence/timing-probes.csv)

提交 PM Review 的优先事项为面向小型 `-r` 链接的轻量 LLVM 依赖原型与保留输出的字符串合并优化。产品源码、完整镜像和待授权设备功能测试均未变更。 [优化提案](LLD_OPTIMIZATION_PROPOSAL.md)
