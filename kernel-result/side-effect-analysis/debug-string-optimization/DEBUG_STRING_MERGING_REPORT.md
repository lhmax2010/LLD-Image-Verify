# LLVM 22.1.8 调试字符串合并优化评估

**保留现有合并实现，结束本轮原型。** 针对 `.debug_str` 偏移搜索的单变量改动保留了固定 kdbus 及最终模块的全部字节。默认配置的链接中位耗时由 **13.790 ms** 增至 **14.425 ms（+4.61%）**，PSS 未见明确改善。候选补丁留作实验记录。 [原型补丁](CANDIDATE_DEBUG_STR_LOOKUP.patch) · [优化建议](DEBUG_STRING_OPTIMIZATION_RECOMMENDATION.md)

## 从输入到重定位的成本

| 环节 | LLVM 22.1.8 的实现 | 固定 kdbus 输入观察 |
| --- | --- | --- |
| 拆分及哈希 | `MergeInputSection::splitStrings` 对单字节字符串用 `strlen` 定界，再以 XXH3 哈希不含终止符的字节。常规路径中的两次读取分别承担查找边界与形成精确哈希。定长记录从步长直接得到边界；宽字符仍按条目查终止符。 | 19 个 `.debug_str`，601,961 Bytes，50,290 个字符串。含终止符的中位长度 11 Bytes，最大 81 Bytes。 |
| 精确去重 | 默认 `-O1` 选用 `MergeNoTailSection`。`getData` 复用 piece 上的 31 位哈希及原输入内存，哈希的高位决定 32 个分片。每个参与者扫描同一批 pieces，仅向其拥有的分片插入。 `StringTableBuilder::add` 用 `DenseMap<CachedHashStringRef, size_t>` 查找并比较字节；只给新的字符串分配输出偏移。 | 43,111 个重复项，7,179 个唯一项。默认 `.debug_str` 去重及偏移重排的插桩中位耗时 0.749 ms。 |
| 尾合并 | `-O2` 下 `MergeTailSection` 用 `StringTableBuilder::finalize` 对唯一项的指针数组做反向多键排序、检查后缀与对齐，并再次走 pieces 查输出偏移。第二次哈希表查找复用 piece 哈希。 | 固定 kdbus 命令走精确去重路径。尾合并保留在单独夹具验证。 |
| 写出 | `MergeNoTailSection::writeTo` 按分片调用 builder，`StringTableBuilder::write(uint8_t*)` 按已算好的偏移拷贝每个唯一字符串到最终缓冲区。这条路径直接向目标缓冲区写，无需 `raw_ostream` 重载使用的整表临时缓冲。 | 输出 `.debug_str` 95,814 Bytes，唯一字符串集合核对一致。写出插桩中位耗时 0.098 ms。 |
| 调试重定位 | ARM 的 `Elf_Rel` 没有单独的 addend 字段。`relocateNonAlloc` 解码隐式 addend，`Symbol::getVA` 经 `SectionBase::getOffset` 进入 `getParentOffset`，使用 `getSectionPiece` 得到 piece 的输出偏移及串内差值。 | 65,005 次 `.debug_str` 查询，独立 ELF 解析发现 64,986 条引用 `.debug_str` 的节符号重定位。仅 78 次相邻精确 offset 重复，约 0.12%。 |

带插桩的 default 样本中，原有 `Split sections` 的中位耗时为 0.604 ms，涵盖多个节类型及 worker 调度；单独对各 `.debug_str` 拆分范围计时相加为 1.869 ms，worker 区间有重叠。单线程拆分范围和 `.debug_str` 去重范围的中位数分别是 0.731 与 0.818 ms。偏移查询采用调用计数，未把时间分摊到每次查询。默认 `Write sections` 包含多个节的复制和重定位，不能作为调试重定位的单项时间。perf 在当前环境受限，独立的插桩二进制用 `LLD_IN_TEST=1` 收集计数，耗时分布不能替代未插桩 A/B。串行诊断中 `Write output file` 出现长尾，原样保留。此前同一固定输入的合并资格对照隔离了整条路径的历史开销，禁用合并会立即丢失体积收益。 [LLVM 输入节源码](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.8/lld/ELF/InputSection.cpp) · [LLVM 合成节源码](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.8/lld/ELF/SyntheticSections.cpp) · [StringTableBuilder 源码](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.8/llvm/lib/MC/StringTableBuilder.cpp) · [时段观测](public-evidence/TRACE_SCOPES_SUMMARY.csv) · [查询计数](public-evidence/MERGE_OFFSET_LOOKUP_COUNTS.csv) · [输入重定位统计](public-evidence/INPUT_RELOCATION_PROFILE.json) · [历史根因报告](../LLD_SIDE_EFFECT_ANALYSIS_REPORT.md)

## 优化空间与上游核对

- 拆分后的 `SectionPiece` 每项 16 Bytes，50,290 项的基本 payload 为 804,640 Bytes，另有 `SmallVector` 增长余量。默认去重的临时表保存引用、缓存哈希和偏移，没有逐字符串的所有权拷贝。多 worker 扫描同一批 piece 的元数据可能有额外开销。不过预分桶需要再写索引和分配临时存储，还会改变调度。直接为每个分片按输入条目预留空间会以全部 50,290 项估计 7,179 个唯一项的需求。此轮只有容量机制和上界估算，没有独立分配量归因。 [输入字符串清单](public-evidence/frozen-debug-str-inventory.json) · [分片原始评审 D27152](https://reviews.llvm.org/D27152)
- 精确路径已经复用内容哈希，碰撞或同内容键仍需比较字符串。合并 `strlen` 与 XXH3 需要保留现有哈希值、分片顺序及输出偏移；修改哈希会改变分片归属，破坏输入固定时的字节约束。上游 D126484 已减少终止符引起的额外哈希工作。D27155 调查过并发表实现，D27146 的近似法会牺牲部分合并收益。本轮无单独哈希或库调用采样证据支持重写。 [D126484](https://reviews.llvm.org/D126484) · [D27155](https://reviews.llvm.org/D27155) · [D27146](https://reviews.llvm.org/D27146)
- 上游 #187916（`42cc454`）为定长记录增加直接寻址，并预计算非节符号的 piece 索引。旧提交 `8565a87` 已简化 `getParentOffset`。固定 ARM 输入 64,986 个引用均为节符号，所以 #187916 的主要加速路径不覆盖本案。上游 #160789 单独记录了 `-r --gc-sections` 的 DWARF 重定位正确性问题。本轮保留原有重定位语义和加载状态。针对该路径检查了 LLVM GitHub 源码、历史 Commit、Issue 和评审，未找到可直接用于此 ARM 节符号加 addend 路径的同一改动。 [#187916](https://github.com/llvm/llvm-project/pull/187916) · [42cc454](https://github.com/llvm/llvm-project/commit/42cc454777274a06933abcd098ec3281158717f9) · [8565a87](https://github.com/llvm/llvm-project/commit/8565a87fd4407dc8c1100fe73d232d7260b98f42) · [#160789](https://github.com/llvm/llvm-project/issues/160789)

## 单变量原型与测量

实验复用 LLVM 22.1.8 的共享基线。重链接基线逐字节匹配前期共享 LLD，候选只替换 `liblldELF.a` 的 `InputSection.cpp.o`。该补丁只对具有有效首 piece 的 `.debug_str` 调整二分搜索范围的收缩方式，保留最后一个 `inputOff <= offset` 的查询语义和原始边界判断。两臂加载同一份 SDK 共享 `libLLVM`，保持原重定位格式。x86-64 反汇编中，基线的通用二分比较使用两个条件移动；候选的专用循环产生数据依赖的条件跳转，入口还需判断节名。该代码生成差异已观测，具体周期损失未单独归因。 [构建基线](public-evidence/build-baseline.json) · [候选构建](public-evidence/build-candidate.json) · [补丁](CANDIDATE_DEBUG_STR_LOOKUP.patch)

| 指标 | 基线中位数 | 候选中位数 | Δ（候选 − 基线） |
| --- | ---: | ---: | ---: |
| 默认链接（ms） | 13.790 | 14.425 | +0.635 |
| 默认链接 P95（ms） | 16.082 | 18.482 | +2.400 |
| 单线程链接（ms） | 13.569 | 14.067 | +0.499 |
| 默认 Peak RSS（KiB） | 70,578 | 70,824 | +246 |
| 单线程 Peak RSS（KiB） | 70,988 | 70,924 | −64 |
| 默认 PSS（KiB，退出前） | 66,537.5 | 66,555 | +17.5 |
| 单线程 PSS（KiB，退出前） | 66,462 | 66,517.5 | +55.5 |
| LLD 文件（Bytes） | 6,388,312 | 6,388,312 | 0 |
| kdbus.o 文件（Bytes） | 1,998,564 | 1,998,564 | 0 |
| 去调试信息的 kdbus.ko（Bytes） | 161,292 | 161,292 | 0 |

每个链接配置各 48 个随机配对块，共 192 个有效样本。额外的 PSS 样本来自每配置 12 个配对块，在同样的 4 CPU mask 上将单个链接进程停在退出前读 `smaps_rollup`；该读数是固定时点的 PSS。默认链接退化的 95% 配对 bootstrap 区间为 **+1.53% 至 +9.27%**。单线程退化为 **+3.67%**，区间 **+0.38% 至 +6.54%**。默认 PSS 差异区间跨零。5% 默认中位提速且置信区间支持收益，是实验采用的推进阈值。测量仅覆盖同一主机、同源 SDK 共享 LLD 与固定 kdbus 输入，实际 Tizen 原始宿主构建没有复刻。 [实验设计](public-evidence/benchmark-design.json) · [计时原始数据](public-evidence/DEBUG_STRING_BENCHMARK_RAW.csv) · [计时汇总](public-evidence/DEBUG_STRING_BENCHMARK_SUMMARY.csv) · [内存原始数据](public-evidence/DEBUG_STRING_MEMORY_RAW.csv) · [内存汇总](public-evidence/DEBUG_STRING_MEMORY_SUMMARY.csv)

## 兼容性和体积核对

- 两臂的 kdbus.o 与 Phase 12 SHA-256 完全一致。输出保留 **506,147 Bytes** 的 `.debug_str` 去重收益；相对 Phase 12 固定 BFD 中间产物仍减少 **506,628 Bytes（20.22%）**。两臂通过 `llvm-dwarfdump --verify`，核对了 73,663 个 ELF 重定位，其中 64,986 个 `R_ARM_ABS32` 指向 `.debug_str`。保留 ARM mapping symbol 的 122 个 `$a` 和 102 个 `$d`。逐字节身份涵盖这些符号的值、位置、区间边界、代码、数据和 ABI 元数据。 [固定 ARM ELF 核对](public-evidence/KDBUS_OUTPUT_VERIFICATION.json) · [Phase 12 产物对照](../../history/phase12_controlled_benchmark/evidence/elf/frozen-intermediate.json)
- 两臂最终链接均执行 Phase 12 固定元数据对象、SDK 脚本及同一 `pahole`、`resolve_btfids` 和 `llvm-strip` 流程。BTF 后的未剥离及剥离 kdbus.ko 均与 Phase 12 逐字节一致，覆盖 kdbus 静态模块符号、导入 CRC 及 BTF 内容。宿主未配置 ARM binfmt，复验以 QEMU 显式执行归档的两个 ARM 后处理程序。 [最终模块复验](public-evidence/kdbus-final-replay.json)
- 44 项通用对照覆盖 ARMv7l、AArch64、x86-64，以及 ET_REL、ET_EXEC、ET_DYN、Full LTO、ThinLTO 和共享库消费者。另有 12 项调试字符串夹具，覆盖空串、重复、尾合并、串内与终止符附近的重定位，加工结果与基线逐字节一致。 [通用兼容性](public-evidence/DEBUG_STRING_COMPATIBILITY_MATRIX.csv) · [调试字符串夹具](public-evidence/DEBUG_STR_FIXTURE_MATRIX.csv) · [复验方法](REPRODUCE.md)
