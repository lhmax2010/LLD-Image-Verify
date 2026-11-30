# 共享 libLLVM 启动优化实验

保留 Clang 与 LLD 共享同一份 `libLLVM.so.22.1`。本轮唯一构建变量为 DSO 的 RELR 打包。它让实验 DSO 减少 **3,940,944 Bytes（2.62%）**，让 4 个 Clang 加 4 个 LLD 的混合 PSS 减少 **3,682 KiB（2.05%）**。同时，`ld.lld --version` 的中位耗时增加 **0.413 ms（5.63%）**。固定 kdbus 链接也没有测到耗时收益。建议维持现有共享链接配置及默认重定位格式，结束本轮构建实验。 [候选排名](SHARED_LLVM_CANDIDATE_RANKING.csv) · [推荐结论](SHARED_LLVM_STARTUP_RECOMMENDATION.md)

## Tizen 发布载荷与启动热点

- 归档的 `clang-accel-x86_64-armv7l 0.4-2.3` 内含 x86-64 LLD 22.1.8 及一份 **83,596,248 Bytes** 的共享 libLLVM。载荷的 companion `llvm-config` 报告 Release、关闭 assertions，以及 X86、ARM、AArch64、BPF 四个 targets。另存的 `llvm-22.1.8-1.6.src.rpm` 在 x86-64 分支采用优化构建和 ThinLTO，并记录了针对 `clang-22` 的 BOLT 流程。该 spec 与归档载荷缺少可核对的逐条构建命令，因此载荷的精确优化级别、ThinLTO、PGO、BOLT 和 interposition 编译配置仍未证实。 [载荷身份与构建证据](../public-evidence/toolchain-and-capability.json)
- 发布 DSO 有 **50,085** 个动态导出，其中 FUNC 38,216、OBJECT 11,868、TLS 1。`.dynsym`、`.dynstr`、`.gnu.hash` 分别为 1,212,288、3,917,025、381,520 Bytes。导出表同时承担 LLVM API、C++ 运行时链接和符号查找；导出总数不能等同于启动查找次数。 [发布 ELF 清单](public-evidence/published-elf-audit.json)
- `.rela.dyn` 含 **86,350** 个无符号查找的相对重定位、18,825 个 `R_X86_64_64`、4,032 个 `GLOB_DAT` 及 7 个 TLS 重定位。`.rela.plt` 另有 **361** 个 `JUMP_SLOT`。`.plt`、`.got`、`.got.plt` 分别为 5,792、32,784、2,912 Bytes。GOT 的已定义 OBJECT 引用有 3,972 个；单次 trace 中 libLLVM 到自身出现 11,530 条启动期 binding，表明大量内部引用仍通过动态符号解析。发布 DSO 的 `BIND_NOW` 未设置，PLT 表项不能全部计入启动期；构造函数在控制权移交前也可触发部分惰性解析。 [重定位及引用分类](public-evidence/published-elf-audit.json) · [Loader 追踪](public-evidence/loader-startup-bindings.json)
- 使用载荷原 loader 跑一次 `LD_DEBUG=statistics,libs,bindings`，归档 Tizen 案例报告 4,100,994 个 loader 时钟周期，其中 3,948,130（96.27%）记入重定位，80,963（1.97%）记入对象载入。这是插桩诊断，包含各 DSO 的工作。A/B 两臂各采一份插桩 trace，启动前的 14,434 条 binding 总数相同，libLLVM 到自身均为 11,421 条。用于预测端到端耗时的是下面的无插桩计时。loader 的 relative 计数从 201,389 变为 35,630，对应报告口径剔除了打包的 165,759 个操作；ELF 解码确认操作总数相同。 [Loader 追踪](public-evidence/loader-startup-bindings.json) · [相对重定位解码](public-evidence/elf-relocation-abi-audit.json)

## 候选方案与单变量实验

1. **RELR** 将密集的相对指针重定位地址编码为位图，仍逐一改写对应地址。预期可以降低只读元数据的驻留和磁盘占用，收益不涉及按名字解析的符号和每进程已写页。真实 Linux 宿主和归档 Tizen loader 均导出 `GLIBC_ABI_DT_RELR`。带 `DT_RELR` 与同名版本依赖的探针在两套 loader 上都正确读出已重定位指针。该探针验证已检查的 loader 能力，发布时仍要核对整个 x86-64 宿主基线。 [Loader 探针](public-evidence/loader-pilot.json) · [LLD 22.1.8 参数文档](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.8/lld/docs/ld.lld.1) · [glibc DT_RELR 支持](https://sourceware.org/pipermail/glibc-cvs/2022q3/079946.html)
2. **`-Bsymbolic-functions` 与 `-fno-semantic-interposition`** 分别作用于共享库最终链接与组件编译。LLVM 的 ELF `llvm-shlib` 规则探测链接器后使用前者，本轮两臂显式保留；上游 PIC 规则也探测在支持的工具链上加后者。没有用关闭这些优化的构建替代现有基线。更广的 `-Bsymbolic` 或全局隐藏符号会改变 C++ 数据、弱符号、RTTI、TLS 以及插件对 ABI 的预期，发布前需要完整消费者清单。仅减少导出数量无法保证启动获益。 [LLVM DSO 链接规则](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.8/llvm/tools/llvm-shlib/CMakeLists.txt) · [LLVM PIC 编译规则](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.8/llvm/cmake/modules/HandleLLVMOptions.cmake)
3. **LLVM 本身的 ThinLTO、PGO 与 DSO BOLT** 可能改变代码布局、内联及触页行为。ThinLTO 已见于历史配方，需匹配载荷才可判断是否应调整；PGO 需要同时覆盖短链接、典型大链接和 Clang 的真实训练数据；当前没有匹配共享库的 BOLT profile，也没有可用于重写的已确认同源未剥离产物。此前同一环境的 perf task-clock 统计和用户态 CPU clock 采样均被拒绝。三者的启动或内存收益未测量。 [历史工具链证据](../public-evidence/toolchain-and-capability.json) · [LLVM 高级构建流程](https://llvm.org/docs/AdvancedBuilds.html) · [Clang ThinLTO](https://clang.llvm.org/docs/ThinLTO.html)

A/B 同用 LLVM 22.1.8 发行源码的 `llvm-shlib` 入口和版本脚本、同一 `libllvm.o`、211 个逐一校验的 PIC 组件归档、同一 LLD 链接器和其他链接选项。实验臂增加 `-z pack-relative-relocs`。重建后分别加载每臂的一份同 SONAME DSO，LLD 与 Clang 可执行文件固定。A/B 归档来自 Noble SDK RelWithDebInfo，覆盖 22 个 targets。该 A/B 为同输入的 DSO 重链接，只能归因到这一对构建。发布 Tizen 的精确开发包与构建命令未从历史快照取得，不能据此推算发布版的耗时或常驻内存。 [构建配置与产物摘要](public-evidence/build-config.json) · [逐个组件指纹](public-evidence/component-inputs.json)

## A/B 测量

改善率用 `(RELA − RELR) / RELA` 计算。表中 Δ 为 RELR 减 RELA。单进程测量采用 48 个配对块、6 个预热块、固定 4 CPU；混合自然完成与退出前内存采样分别采用 16 和 12 个配对块，各预热 1 块，固定 8 CPU。P95 为最近秩，区间为 4,000 次按块重采样的 95% bootstrap 区间。主机为 Intel Core Ultra 7 265，实验 loader 为 Ubuntu glibc 2.39。 [实验设计](public-evidence/benchmark-design.json)

| 指标 | RELA 中位数 | RELR 中位数 | Δ | RELA / RELR P95 |
| --- | ---: | ---: | ---: | ---: |
| LLD `--version` 耗时（ms） | 7.330 | 7.743 | +0.413 | 8.721 / 9.315 |
| kdbus 链接耗时（ms） | 14.213 | 14.647 | +0.433 | 16.575 / 18.414 |
| LLD `--version` Peak RSS（KiB） | 64,126 | 60,128 | −3,998 | 64,256 / 60,244 |
| kdbus 链接 Peak RSS（KiB） | 74,996 | 71,582 | −3,414 | 75,216 / 71,876 |
| 混合批次自然完成耗时（ms） | 65.733 | 65.763 | +0.030 | 72.174 / 99.592 |
| 混合批次 PSS（KiB，退出前） | 179,665.5 | 175,983.5 | −3,682 | 179,918 / 176,240 |
| 其中 libLLVM 映射 PSS（KiB） | 82,883.5 | 79,115 | −3,768.5 | 82,948 / 79,300 |
| 混合批次 Private Dirty（KiB） | 79,180 | 79,226 | +46 | 79,324 / 79,336 |

`--version` 耗时增加的 95% 区间为 **2.19% 至 9.30%**。kdbus 耗时区间从降低 0.66% 到增加 9.04%，没有观测到可确认的链接提速。两个 Peak RSS 分别降低 **6.23%** 和 **4.55%**。混合 PSS 降低 **2.05%**，95% 区间为 **1.95% 至 2.11%**，与 libLLVM 文件映射变化量接近，Private Dirty 的整体变化很小。所有退出前批次的八个工具进程均映射了各自实验臂的同一个库文件。PSS 是这一采样点的各进程比例分摊之和。自然批次 P95 在 16 个样本下是最大值，仅作尾部风险信号。 [单进程原始数据](public-evidence/SHARED_LLVM_STARTUP_BENCHMARK_RAW.csv) · [单进程汇总](public-evidence/SHARED_LLVM_STARTUP_SUMMARY.csv) · [混合批次原始数据](public-evidence/SHARED_LLVM_MIXED_COHORT_RAW.csv) · [按进程数据](public-evidence/SHARED_LLVM_MIXED_PROCESS_RAW.csv) · [混合批次汇总](public-evidence/SHARED_LLVM_MIXED_COHORT_SUMMARY.csv)

| 磁盘与重定位 | RELA | RELR |
| --- | ---: | ---: |
| libLLVM 文件大小（Bytes） | 150,131,336 | 146,190,392 |
| 同一套八个 LLVM/Clang 运行包文件的安装大小（Bytes） | 364,884,191 | 360,943,247 |
| 动态重定位表（含 PLT，Bytes） | 4,670,928 | 729,792 |
| 相对重定位操作数 | 165,759 | 165,759 |
| 全部动态重定位操作数 | 194,622 | 194,622 |
| 导出符号数 | 57,255 | 57,255 |

两臂的非相对重定位分类、GOT/PLT 大小以及动态导出的符号名和符号版本、类型、绑定、可见性、对象与 TLS 大小完全一致。`.relr.dyn` 用 37,080 Bytes 保存相对重定位编码。运行包安装大小按同一份 463 个普通文件的 SDK 安装树，仅替换 libLLVM 计算，减少 **1.08%**。与未重建 SDK 相比，两臂均保留被检查的全部 SDK 动态导出，并多出相同的 39 个导出。结论范围为受控 A/B 及已测试的消费者。 [重定位与导出清单](public-evidence/elf-relocation-abi-audit.json) · [安装大小范围](public-evidence/toolchain-size.json)

## 兼容性与交付范围

- 66/66 项通过，原 SDK、重建 RELA、重建 RELR 各 22 项。覆盖 ARMv7l、AArch64、x86-64，原生 ELF 的 ET_REL、ET_EXEC、ET_DYN，以及 Full LTO 和 ThinLTO 的 ET_EXEC、ET_DYN。三个目标的可执行文件和共享库消费者执行结果均符合预期。另有 27 项 Clang 原生 ELF / Full LTO / ThinLTO 产物核对通过。 [兼容性矩阵](public-evidence/SHARED_LLVM_COMPATIBILITY_MATRIX.csv) · [Clang 输出证据](public-evidence/clang-output-identity.json)
- 两臂固定 kdbus 输出含 `.debug_str`，并与 Phase 12 的 `e5b8c3d1bcb0b9ddc180c842269c435ffc95840831ad75c313ba3f42682b7c99` 完全一致。96 次计时链接也逐一核对了该 SHA-256。上一阶段的 Debug String Merging 收益在固定输入中得到保留。 [固定输出指纹](public-evidence/kdbus-output-identity.json) · [Phase 12 所用隔离夹具](../lightweight-linkage/REPRODUCE.md)
- 归档涵盖版本核对、受控共享库重链接、loader 功能探针及上述基准。产品源码和镜像没有进入构建，实验没有用到目标设备。实际 Tizen 打包宿主、完整 LLVM 插件生态及整套产品构建仍处于本轮验证范围之外。 [本地复现步骤](REPRODUCE.md)
